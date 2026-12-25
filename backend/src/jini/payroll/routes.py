"""Paie : routes (SPEC §6.J, RG-25 à RG-27, ADR-0048).

Président et finance (`payroll.manage`) :
- `GET /api/payroll?period=AAAA-MM` : les personnes du mois, leurs éléments et leur fiche ;
- `POST /api/payroll/contracts`, `…/items`, `…/items/{id}/cancel` : préparation, avec pourquoi ;
- `POST /api/payroll/export` : le classeur à remettre au comptable (audité) ;
- `POST /api/payroll/import/preview` puis `…/commit` : contrôles, puis une fiche par personne ;
- `POST /api/payroll/payslips` : dépôt d'un PDF du comptable ; `…/payslips/match` propose la
  personne de chaque fichier d'après son nom, `…/payslips/batch` dépose ensemble les fiches
  confirmées (tout ou rien, une notification par personne).
Fondateurs, associés, Président et finance (`payroll.mass_read`) : `GET /api/payroll/mass`,
totaux par pôle sans aucun salaire reconnaissable.
Chacun (`payslips.read_own`) : `GET /api/payslips`, un lien à usage unique, le téléchargement.

Menaces : lire la fiche d'un collègue (périmètre vérifié à la liste, au lien et au
téléchargement ; même réponse 404 que pour une fiche inconnue) ; un fondateur ou un associé qui
voit les salaires (aucun droit, et le droit ne s'accorde pas, `policies.role_rights`) ; importer
autre chose que ce qu'on a relu (l'import recontrôle tout et refuse s'il reste un problème) ;
formule piégée dans le classeur (textes neutralisés) ; une fiche déposée chez la mauvaise
personne (Jini propose, la finance confirme chaque ligne ; un nom ambigu ne propose personne) ;
déposer le fichier d'un autre (seuls ses propres fichiers, vérifiés ligne par ligne). Le journal
d'audit ne porte aucun montant.
"""

import hashlib
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.budgets.service import budgets_of
from jini.capital.amounts import whole_xaf
from jini.capital.models import Shareholder
from jini.capital.notify import notify
from jini.dates import COMPANY_START, EntryDate, local_day
from jini.db.session import db_session
from jini.documents import engine
from jini.documents.builtin import PAYSLIP
from jini.documents.routes import content, to_pdf
from jini.entries import EntryModel
from jini.files.models import StoredFile
from jini.files.routes import (
    LinkOut,
    issue_link,
    read_own_file,
    serve,
    take_link,
    upload_rate_limit,
)
from jini.files.types import MEDIA_TYPES, FileKind
from jini.http.file_response import TemplateFileResponse, VerifiedFileResponse
from jini.identity.models import FunctionAssignment, User
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.mail import JiniPath, NotificationTitle
from jini.organisation.models import Department, PersonProfile
from jini.payroll import workbook
from jini.payroll.models import (
    EmploymentContract,
    PayrollItem,
    PayrollItemCancellation,
    Payslip,
)
from jini.policies import payroll as policy
from jini.signatures.service import context, store_pdf

router = APIRouter(tags=["payroll"])
DB = Annotated[Session, Depends(db_session, scope="function")]
Manager = Annotated[CurrentSession, requires(Permission.PAYROLL_MANAGE)]
ManagerWrite = Annotated[CurrentSession, requires(Permission.PAYROLL_MANAGE, csrf=True)]
# Contrats et salaires, classeur complet, import des fiches : authentification récente (audit F7).
ManagerSensitive = Annotated[
    CurrentSession, requires(Permission.PAYROLL_MANAGE, csrf=True, recent_auth=True)
]
Own = Annotated[CurrentSession, requires(Permission.PAYSLIPS_READ_OWN)]
MassReader = Annotated[CurrentSession, requires(Permission.PAYROLL_MASS_READ)]
PERIOD = r"^20\d\d-(0[1-9]|1[0-2])$"
Period = Annotated[str, Field(pattern=PERIOD)]
NOT_FOUND = {"code": "payslip_not_found", "message": "Fiche introuvable."}
# Une fiche demande une conversion : au-delà, importer en plusieurs fichiers.
MAX_GENERATED = 100


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _period(value: str, at: datetime) -> date:
    period = date(int(value[:4]), int(value[5:]), 1)
    chosen = policy.may_choose_month(period, local_day(at), COMPANY_START)
    if not chosen.allowed:
        raise _refused(422, "period_out_of_range", chosen.reason or "Mois refusé.")
    return period


def reference(user_id: uuid.UUID) -> str:
    """Référence courte et stable d'une personne dans le classeur : ni nom ni identifiant."""
    return "E-" + hashlib.sha256(b"jini.payroll:" + user_id.bytes).hexdigest()[:8].upper()


# --- Modèles ---


class ContractOut(BaseModel):
    job_title: str
    department_id: uuid.UUID | None
    contract_type: str
    hired_on: date
    ended_on: date | None
    base_salary_xaf: Decimal


class ItemOut(BaseModel):
    id: uuid.UUID
    kind: str
    unit: str
    quantity: Decimal
    rationale: str


class PayslipOut(BaseModel):
    id: uuid.UUID
    period: str
    source: str
    rectification: bool
    rationale: str | None
    created_at: datetime


class EmployeeOut(BaseModel):
    user_id: uuid.UUID
    name: str
    department: str | None
    contract: ContractOut | None
    items: list[ItemOut]
    # La plus récente d'abord ; une rectificative ne cache pas celle qu'elle corrige.
    payslips: list[PayslipOut]


class DepartmentOption(BaseModel):
    id: uuid.UUID
    name: str


class Totals(BaseModel):
    gross_xaf: Decimal
    net_xaf: Decimal
    payslips: int


class PayrollView(BaseModel):
    period: str
    employees: list[EmployeeOut]
    departments: list[DepartmentOption]
    totals: Totals


class ContractIn(EntryModel):
    user_id: uuid.UUID
    job_title: str = Field(min_length=2, max_length=120)
    department_id: uuid.UUID | None = None
    contract_type: Literal["permanent", "fixed_term", "internship", "other"]
    hired_on: EntryDate
    ended_on: EntryDate | None = None
    base_salary_xaf: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    rationale: str = Field(min_length=3, max_length=500)


class ItemIn(EntryModel):
    user_id: uuid.UUID
    period: Period
    kind: Literal["bonus", "overtime", "absence", "leave", "advance"]
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    rationale: str = Field(min_length=3, max_length=500)


class ReasonIn(EntryModel):
    rationale: str = Field(min_length=3, max_length=500)


class PeriodIn(BaseModel):
    period: Period


class ImportIn(EntryModel):
    period: Period
    file_id: uuid.UUID


class CommitIn(ImportIn):
    # Obligatoire si une fiche existe déjà ce mois-ci : elle sera rectifiée, jamais remplacée.
    rationale: str | None = Field(default=None, min_length=3, max_length=500)


class LineOut(BaseModel):
    label: str
    amount: Decimal


class PreviewRow(BaseModel):
    line: int
    name: str
    gross: Decimal | None
    deductions: Decimal | None
    net: Decimal | None
    lines: list[LineOut]
    rectifies: bool
    problems: list[str]


class PreviewOut(BaseModel):
    rows: list[PreviewRow]
    # Problème du fichier entier (mauvais mois), puis personnes attendues et absentes du fichier.
    problem: str | None
    absent: list[str]
    ready: bool


class DepositIn(EntryModel):
    period: Period
    user_id: uuid.UUID
    file_id: uuid.UUID
    rationale: str | None = Field(default=None, min_length=3, max_length=500)


class Done(BaseModel):
    payslips: int


class MyPayslips(BaseModel):
    payslips: list[PayslipOut]


# --- Lecture ---


def _contracts(db: Session) -> dict[uuid.UUID, EmploymentContract]:
    rows = db.scalars(select(EmploymentContract).order_by(EmploymentContract.seq))
    return {row.user_id: row for row in rows}


def _items(db: Session, period: date) -> dict[uuid.UUID, list[PayrollItem]]:
    found: dict[uuid.UUID, list[PayrollItem]] = {}
    for row in db.scalars(
        select(PayrollItem)
        .where(
            PayrollItem.period == period,
            PayrollItem.id.not_in(select(PayrollItemCancellation.item_id)),
        )
        .order_by(PayrollItem.created_at)
    ):
        found.setdefault(row.user_id, []).append(row)
    return found


def _payslips(db: Session, period: date) -> dict[uuid.UUID, list[Payslip]]:
    found: dict[uuid.UUID, list[Payslip]] = {}
    for row in db.scalars(
        select(Payslip).where(Payslip.period == period).order_by(Payslip.seq.desc())
    ):
        found.setdefault(row.user_id, []).append(row)
    return found


def _names(db: Session) -> dict[uuid.UUID, str]:
    return {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
            .join(User, User.id == PersonProfile.user_id)
            .where(User.status == "active")
            .order_by(PersonProfile.family_name, PersonProfile.given_name)
        )
    }


def _outside(db: Session) -> set[uuid.UUID]:
    """Associés extérieurs sans fonction : ils investissent, ils ne sont pas salariés. Les
    proposer ici (« Contrat à saisir ») laisserait croire qu'il manque quelque chose."""
    working = select(FunctionAssignment.user_id).where(FunctionAssignment.ended_at.is_(None))
    return set(
        db.scalars(
            select(Shareholder.user_id).where(
                Shareholder.kind == "external_shareholder", Shareholder.user_id.not_in(working)
            )
        )
    )


def _payslip_out(row: Payslip) -> PayslipOut:
    return PayslipOut(
        id=row.id,
        period=f"{row.period:%Y-%m}",
        source=row.source,
        rectification=row.rectifies_id is not None,
        rationale=row.rationale,
        created_at=row.created_at,
    )


def _view(db: Session, period: date) -> PayrollView:
    contracts, items, slips = _contracts(db), _items(db, period), _payslips(db, period)
    departments = {
        d: name
        for d, name in db.execute(
            select(Department.id, Department.name)
            .where(Department.active)
            .order_by(Department.name)
        )
    }
    employees = []
    outside = _outside(db)
    for user_id, name in _names(db).items():
        contract = contracts.get(user_id)
        if user_id in outside and not (contract or user_id in slips or user_id in items):
            continue
        gone = contract is not None and not policy.under_contract(
            contract.hired_on, contract.ended_on, period
        )
        if gone and user_id not in slips and user_id not in items:
            continue
        employees.append(
            EmployeeOut(
                user_id=user_id,
                name=name,
                department=departments.get(contract.department_id)
                if contract and contract.department_id
                else None,
                contract=ContractOut.model_validate(contract, from_attributes=True)
                if contract
                else None,
                items=[
                    ItemOut(
                        id=i.id,
                        kind=i.kind,
                        unit=policy.UNITS[i.kind],
                        quantity=i.quantity,
                        rationale=i.rationale,
                    )
                    for i in items.get(user_id, [])
                ],
                payslips=[_payslip_out(p) for p in slips.get(user_id, [])],
            )
        )
    current = [rows[0] for rows in slips.values()]
    return PayrollView(
        period=f"{period:%Y-%m}",
        employees=employees,
        departments=[DepartmentOption(id=k, name=v) for k, v in departments.items()],
        totals=Totals(
            gross_xaf=sum((p.gross_xaf for p in current if p.gross_xaf is not None), Decimal(0)),
            net_xaf=sum((p.net_xaf for p in current if p.net_xaf is not None), Decimal(0)),
            payslips=len(current),
        ),
    )


# --- Masse salariale (SPEC §3.3) : totaux seulement, ni nom ni poste ---


class MassGroupOut(BaseModel):
    # None : « Autres pôles » (petits pôles et personnes sans pôle, regroupés).
    department_id: uuid.UUID | None
    name: str
    headcount: int
    total_xaf: Decimal
    budget_xaf: Decimal | None


class MassOut(BaseModel):
    period: str
    headcount: int
    # Absent quand moins de deux personnes : le total serait un salaire.
    total_xaf: Decimal | None
    groups: list[MassGroupOut]


@router.get("/payroll/mass", response_model=MassOut)
def payroll_mass(request: Request, _session: MassReader, db: DB, period: Period) -> MassOut:
    """Salaires de base des contrats en vigueur ce mois-ci, regroupés sans laisser reconnaître
    un salaire (`policies.payroll.payroll_mass`)."""
    month = _period(period, now(request))
    active = set(db.scalars(select(User.id).where(User.status == "active")))
    salaries = [
        (row.department_id, row.base_salary_xaf)
        for user_id, row in _contracts(db).items()
        if user_id in active and policy.under_contract(row.hired_on, row.ended_on, month)
    ]
    mass = policy.payroll_mass(salaries)
    names = {d: n for d, n in db.execute(select(Department.id, Department.name))}
    budgets = budgets_of(db, month)
    groups = [
        MassGroupOut(
            department_id=g.department_id,
            name=names.get(g.department_id, "Pôle") if g.department_id else "Autres pôles",
            headcount=g.headcount,
            total_xaf=g.total_xaf,
            budget_xaf=budgets.get(g.department_id) if g.department_id else None,
        )
        for g in (*mass.departments, *([mass.others] if mass.others else []))
    ]
    return MassOut(
        period=f"{month:%Y-%m}", headcount=mass.headcount, total_xaf=mass.total_xaf, groups=groups
    )


@router.get("/payroll", response_model=PayrollView)
def payroll(request: Request, _session: Manager, db: DB, period: Period) -> PayrollView:
    return _view(db, _period(period, now(request)))


# --- Préparation ---


def _audit(
    request: Request,
    db: Session,
    session: CurrentSession,
    action: str,
    resource: tuple[str, uuid.UUID],
    at: datetime,
    after: dict[str, object] | None = None,
) -> None:
    record_event(
        db,
        category=Category.BUSINESS,
        action=action,
        actor_id=session.user_id,
        resource_type=resource[0],
        resource_id=resource[1],
        occurred_at=at,
        after=after,
        context=context(request),
    )


def _active(db: Session, user_id: uuid.UUID) -> None:
    user = db.get(User, user_id)
    if user is None or user.status != "active":
        raise _refused(404, "person_not_found", "Personne introuvable.")


@router.post("/payroll/contracts", response_model=ContractOut, status_code=201)
def set_contract(
    request: Request, body: ContractIn, session: ManagerSensitive, db: DB
) -> ContractOut:
    """Fiche contrat ; une modification ajoute une version, l'ancienne reste."""
    at = now(request)
    _active(db, body.user_id)
    if body.ended_on is not None and body.ended_on < body.hired_on:
        raise _refused(422, "contract_dates", "La fin vient après l'embauche.")
    if body.department_id is not None and db.get(Department, body.department_id) is None:
        raise _refused(404, "department_not_found", "Pôle introuvable.")
    whole_xaf(body.base_salary_xaf)
    row = EmploymentContract(**body.model_dump(), created_by=session.user_id, created_at=at)
    db.add(row)
    db.flush()
    _audit(request, db, session, "payroll.contract_set", ("employment_contract", row.id), at)
    return ContractOut.model_validate(row, from_attributes=True)


@router.post("/payroll/items", response_model=ItemOut, status_code=201)
def add_item(request: Request, body: ItemIn, session: ManagerWrite, db: DB) -> ItemOut:
    at = now(request)
    _active(db, body.user_id)
    row = PayrollItem(
        period=_period(body.period, at),
        user_id=body.user_id,
        kind=body.kind,
        quantity=whole_xaf(body.quantity) if body.kind in ("bonus", "advance") else body.quantity,
        rationale=body.rationale.strip(),
        created_by=session.user_id,
        created_at=at,
    )
    db.add(row)
    db.flush()
    _audit(request, db, session, "payroll.item_added", ("payroll_item", row.id), at)
    return ItemOut(
        id=row.id,
        kind=row.kind,
        unit=policy.UNITS[row.kind],
        quantity=row.quantity,
        rationale=row.rationale,
    )


@router.post("/payroll/items/{item_id}/cancel", response_model=Done)
def cancel_item(
    request: Request, item_id: uuid.UUID, body: ReasonIn, session: ManagerWrite, db: DB
) -> Done:
    at = now(request)
    if db.get(PayrollItem, item_id) is None:
        raise _refused(404, "item_not_found", "Élément introuvable.")
    if db.get(PayrollItemCancellation, item_id) is not None:
        raise _refused(409, "item_already_cancelled", "Élément déjà annulé.")
    db.add(
        PayrollItemCancellation(
            item_id=item_id,
            rationale=body.rationale.strip(),
            cancelled_by=session.user_id,
            cancelled_at=at,
        )
    )
    db.flush()
    _audit(request, db, session, "payroll.item_cancelled", ("payroll_item", item_id), at)
    return Done(payslips=0)


def _expected(db: Session, period: date) -> dict[uuid.UUID, EmploymentContract]:
    active = _names(db)
    return {
        user: contract
        for user, contract in _contracts(db).items()
        if user in active and policy.under_contract(contract.hired_on, contract.ended_on, period)
    }


@router.post("/payroll/export", response_class=TemplateFileResponse)
def export(
    request: Request, body: PeriodIn, session: ManagerSensitive, db: DB
) -> TemplateFileResponse:
    at = now(request)
    period = _period(body.period, at)
    names, items = _names(db), _items(db, period)
    departments = {d: n for d, n in db.execute(select(Department.id, Department.name))}
    people = []
    for user, contract in _expected(db, period).items():
        totals: dict[str, Decimal] = {}
        for item in items.get(user, []):
            totals[item.kind] = totals.get(item.kind, Decimal(0)) + item.quantity
        people.append(
            workbook.Person(
                reference(user),
                names[user],
                contract.job_title,
                departments.get(contract.department_id, "") if contract.department_id else "",
                contract.base_salary_xaf,
                totals,
            )
        )
    if not people:
        raise _refused(409, "payroll_empty", "Ajoutez d'abord une fiche contrat.")
    people.sort(key=lambda p: p.name)
    _audit(request, db, session, "payroll.exported", ("user", session.user_id), at)
    return TemplateFileResponse(
        content=workbook.write(period, people),
        media_type=MEDIA_TYPES[FileKind.XLSX],
        headers={"content-disposition": f'attachment; filename="paie-{body.period}.xlsx"'},
    )


# --- Import du fichier du comptable ---


def _checked(
    request: Request, db: Session, session: CurrentSession, body: ImportIn
) -> tuple[list[policy.Checked], str | None, list[uuid.UUID]]:
    stored, data = read_own_file(request, db, session.user_id, body.file_id)
    if stored.kind != FileKind.XLSX.value:
        raise _refused(422, "payroll_file_refused", "Un fichier Excel (.xlsx) est attendu.")
    try:
        written, rows = workbook.read(data)
    except workbook.WorkbookRefusedError as exc:
        raise _refused(422, "payroll_file_refused", str(exc)) from exc
    period = _period(body.period, now(request))
    people = {reference(u): u for u in _expected(db, period)}
    checked = policy.check(rows, people)
    problem = None
    if written is not None and written != period:
        problem = (
            f"Ce fichier est celui de {workbook.label(written)}, pas {workbook.label(period)}."
        )
    present = {c.user_id for c in checked}
    return checked, problem, [u for u in people.values() if u not in present]


@router.post("/payroll/import/preview", response_model=PreviewOut)
def preview(request: Request, body: ImportIn, session: ManagerWrite, db: DB) -> PreviewOut:
    checked, problem, absent = _checked(request, db, session, body)
    names, slips = _names(db), _payslips(db, _period(body.period, now(request)))
    return PreviewOut(
        rows=[
            PreviewRow(
                line=c.row.line,
                name=names.get(c.user_id, c.row.name) if c.user_id else c.row.name,
                gross=c.row.gross,
                deductions=c.row.deductions,
                net=c.row.net,
                lines=[LineOut(label=label, amount=amount) for label, amount in c.row.lines],
                rectifies=c.user_id in slips,
                problems=list(c.problems),
            )
            for c in checked
        ],
        problem=problem,
        absent=[names[u] for u in absent],
        ready=problem is None and all(not c.problems for c in checked),
    )


def _amount(value: Decimal) -> str:
    """« 1 250 000 XAF », avec des espaces insécables ; les centimes seulement s'il y en a."""
    shown = f"{value:,.2f}" if value % 1 else f"{value:,.0f}"
    return shown.replace(",", "\u00a0").replace(".", ",") + "\u00a0XAF"


def _lock(db: Session) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('jini.payroll', 0))"))


def _rectified(
    slips: dict[uuid.UUID, list[Payslip]], user: uuid.UUID, rationale: str | None
) -> tuple[uuid.UUID | None, str | None]:
    """Fiche corrigée par la nouvelle et son pourquoi ; rien pour une première fiche."""
    previous = slips.get(user)
    if not previous:
        return None, None
    if not rationale or len(rationale.strip()) < 3:
        raise _refused(
            409, "payslip_exists", "Une fiche existe déjà ce mois-ci : dites pourquoi la corriger."
        )
    return previous[0].id, rationale.strip()


@router.post(
    "/payroll/import/commit", response_model=Done, dependencies=[Depends(upload_rate_limit)]
)
def commit(request: Request, body: CommitIn, session: ManagerSensitive, db: DB) -> Done:
    """Une fiche par ligne, toutes ou aucune. Les contrôles sont refaits ici."""
    at = now(request)
    period = _period(body.period, at)
    _lock(db)
    checked, problem, _ = _checked(request, db, session, body)
    if problem or any(c.problems for c in checked):
        raise _refused(422, "payroll_not_ready", "Corrigez le fichier, puis chargez-le à nouveau.")
    if len(checked) > MAX_GENERATED:
        raise _refused(422, "payroll_too_many", f"{MAX_GENERATED} fiches au plus par fichier.")
    slips, names, contracts = _payslips(db, period), _names(db), _contracts(db)
    items = _items(db, period)
    departments = {d: n for d, n in db.execute(select(Department.id, Department.name))}
    template, version = content(request, db, PAYSLIP)
    provisional = version is None or version.status != "validated"
    known = {f.name for f in engine.read_fields(template)[0]}
    ready: list[tuple[policy.Checked, uuid.UUID, uuid.UUID | None, str | None, bytes]] = []
    for c in checked:
        if (
            c.user_id is None
            or c.row.gross is None
            or c.row.deductions is None
            or c.row.net is None
        ):
            raise _refused(422, "payroll_not_ready", "Ligne incomplète.")
        rectifies, rationale = _rectified(slips, c.user_id, body.rationale)
        contract = contracts[c.user_id]
        values = {
            "periode": workbook.label(period).capitalize()
            + (" (fiche rectificative)" if rectifies else ""),
            "nom_employe": names[c.user_id],
            "poste": contract.job_title,
            "pole": departments.get(contract.department_id, "") if contract.department_id else "",
            "date_embauche": f"{contract.hired_on:%d/%m/%Y}",
            "salaire_base": _amount(contract.base_salary_xaf),
            "montant_brut": _amount(c.row.gross),
            "montant_retenues": _amount(c.row.deductions),
            "montant_net": _amount(c.row.net),
            "date_du_jour": f"{at:%d/%m/%Y}",
        }
        unknown = known - values.keys()
        if unknown:
            raise _refused(
                422,
                "payslip_template_fields",
                f"Le modèle de fiche a un champ que la paie ne connaît pas : {sorted(unknown)[0]}.",
            )
        lines = [("Salaire de base", values["salaire_base"])]
        for kind, title in (("bonus", "Primes"), ("advance", "Avances déjà versées")):
            total = sum(
                (i.quantity for i in items.get(c.user_id, []) if i.kind == kind), Decimal(0)
            )
            if total:
                lines.append((title, _amount(total)))
        lines += [(label, _amount(amount)) for label, amount in c.row.lines]
        docx = engine.fill(template, values, lines)
        ready.append((c, c.user_id, rectifies, rationale, to_pdf(request, docx, provisional)))
    for c, user, rectifies, rationale, pdf in ready:
        stored = store_pdf(
            request, db, pdf, f"fiche-de-paie-{body.period}.pdf", session.user_id, at
        )
        row = Payslip(
            user_id=user,
            period=period,
            file_id=stored.id,
            source="generated",
            template_version=version.version if version else 0,
            rectifies_id=rectifies,
            rationale=rationale,
            gross_xaf=c.row.gross,
            deductions_xaf=c.row.deductions,
            net_xaf=c.row.net,
            created_by=session.user_id,
            created_at=at,
        )
        db.add(row)
        db.flush()
        _deposited(request, db, session, row, at)
    _notify(request, db, {user for _, user, *_ in ready})
    return Done(payslips=len(ready))


def _deposit_one(
    request: Request,
    db: Session,
    session: CurrentSession,
    period: date,
    body: "BatchLine | DepositIn",
    at: datetime,
) -> Payslip:
    """Une fiche du comptable, déposée telle quelle : PDF à soi, jamais réutilisé, rectificative
    avec son pourquoi si une fiche existe déjà ce mois-ci."""
    _active(db, body.user_id)
    stored, _ = read_own_file(request, db, session.user_id, body.file_id)
    if stored.kind != FileKind.PDF.value:
        raise _refused(422, "payslip_pdf_required", "Une fiche de paie se dépose en PDF.")
    if db.scalar(select(Payslip.id).where(Payslip.file_id == stored.id)):
        raise _refused(409, "payslip_file_used", "Ce fichier est déjà une fiche de paie.")
    rectifies, rationale = _rectified(_payslips(db, period), body.user_id, body.rationale)
    row = Payslip(
        user_id=body.user_id,
        period=period,
        file_id=stored.id,
        source="uploaded",
        rectifies_id=rectifies,
        rationale=rationale,
        created_by=session.user_id,
        created_at=at,
    )
    db.add(row)
    db.flush()
    _deposited(request, db, session, row, at)
    return row


@router.post("/payroll/payslips", response_model=PayslipOut, status_code=201)
def deposit(request: Request, body: DepositIn, session: ManagerWrite, db: DB) -> PayslipOut:
    """Fiche produite par l'outil du comptable, déposée telle quelle."""
    at = now(request)
    period = _period(body.period, at)
    _lock(db)
    row = _deposit_one(request, db, session, period, body, at)
    _notify(request, db, {body.user_id})
    return _payslip_out(row)


# --- Dépôt groupé (#170) : Jini propose, la finance confirme, tout part ensemble ---

MAX_BATCH = 100


class MatchIn(BaseModel):
    filenames: list[Annotated[str, Field(min_length=1, max_length=255)]] = Field(
        min_length=1, max_length=MAX_BATCH
    )


class MatchLine(BaseModel):
    filename: str
    user_id: uuid.UUID | None


class MatchOut(BaseModel):
    lines: list[MatchLine]


class BatchLine(EntryModel):
    user_id: uuid.UUID
    file_id: uuid.UUID
    rationale: str | None = Field(default=None, min_length=3, max_length=500)


class BatchIn(BaseModel):
    period: Period
    lines: list[BatchLine] = Field(min_length=1, max_length=MAX_BATCH)


@router.post("/payroll/payslips/match", response_model=MatchOut)
def match(body: MatchIn, _session: ManagerWrite, db: DB) -> MatchOut:
    """À qui va chaque fichier, d'après son nom (`policies.payroll.match_payslip`) ; une
    proposition seulement, rien n'est enregistré."""
    people = [
        policy.Person(uid, given, family, reference(uid))
        for uid, given, family in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
            .join(User, User.id == PersonProfile.user_id)
            .where(User.status == "active")
        )
    ]
    return MatchOut(
        lines=[
            MatchLine(filename=f, user_id=policy.match_payslip(f, people)) for f in body.filenames
        ]
    )


@router.post("/payroll/payslips/batch", response_model=Done, status_code=201)
def deposit_batch(request: Request, body: BatchIn, session: ManagerWrite, db: DB) -> Done:
    """Toutes les fiches confirmées d'un mois, ensemble : une erreur et rien n'est déposé."""
    at = now(request)
    period = _period(body.period, at)
    users = [line.user_id for line in body.lines]
    files = [line.file_id for line in body.lines]
    if len(set(users)) != len(users):
        raise _refused(422, "payslip_person_twice", "Une personne reçoit deux fiches.")
    if len(set(files)) != len(files):
        raise _refused(422, "payslip_file_twice", "Un fichier est choisi deux fois.")
    _lock(db)
    for line in body.lines:
        _deposit_one(request, db, session, period, line, at)
    _notify(request, db, set(users))
    return Done(payslips=len(body.lines))


def _deposited(
    request: Request, db: Session, session: CurrentSession, row: Payslip, at: datetime
) -> None:
    after: dict[str, object] = {"file_id": row.file_id}
    if row.rectifies_id:
        after["rectifies_id"] = row.rectifies_id
    _audit(request, db, session, "payslip.deposited", ("payslip", row.id), at, after)


def _notify(request: Request, db: Session, users: set[uuid.UUID]) -> None:
    notify(
        db,
        request.app.state.mail_sender,
        users,
        NotificationTitle.PAYSLIP_AVAILABLE,
        path=JiniPath("/fiches-de-paie"),
    )


# --- Consultation (RG-25) ---


def _visible(db: Session, session: CurrentSession, payslip_id: uuid.UUID, at: datetime) -> Payslip:
    """La sienne, ou toutes pour le Président et la finance ; sinon introuvable."""
    row = db.get(Payslip, payslip_id)
    if row is not None and row.user_id != session.user_id:
        # Effectives : sans passkey, un rôle sensible n'ouvre que sa propre fiche.
        rights = effective_permissions(
            roles_of(db, session.user_id, at), session.amr, session.passkey_count
        )
        if Permission.PAYROLL_MANAGE not in rights:
            row = None
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row


@router.get("/payslips", response_model=MyPayslips)
def my_payslips(session: Own, db: DB) -> MyPayslips:
    rows = db.scalars(
        select(Payslip)
        .where(Payslip.user_id == session.user_id)
        .order_by(Payslip.period.desc(), Payslip.seq.desc())
    )
    return MyPayslips(payslips=[_payslip_out(r) for r in rows])


@router.post("/payslips/{payslip_id}/link", response_model=LinkOut)
def payslip_link(
    request: Request,
    payslip_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.PAYSLIPS_READ_OWN, csrf=True)],
    db: DB,
) -> LinkOut:
    at = now(request)
    row = _visible(db, session, payslip_id, at)
    _audit(request, db, session, "payslip.opened", ("payslip", row.id), at)
    return issue_link(request, db, session.user_id, row.file_id, "/api/payslips/download")


@router.get("/payslips/download/{token}", response_class=VerifiedFileResponse)
def payslip_download(request: Request, token: str, session: Own, db: DB) -> VerifiedFileResponse:
    link = take_link(request, db, session.user_id, token)
    payslip_id = db.scalar(select(Payslip.id).where(Payslip.file_id == link.file_id))
    if payslip_id is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    _visible(db, session, payslip_id, now(request))
    return serve(request, db, session.user_id, link, db.get_one(StoredFile, link.file_id))
