"""Dépenses (SPEC §6.C, circuit §5.3, RG-10) : saisie, liste, validation, refus.

Périmètre (§3.2, §10.3) :
- l'employé voit ses propres dépenses ;
- le responsable de pôle voit celles de son pôle ;
- le Président, la finance et les fondateurs voient tout (`EXPENSES_READ_ALL`) ;
- un associé extérieur n'en voit aucune ici (totaux au lot suivant, RG-17).
Saisie : dans un pôle où l'auteur exerce une fonction ; le Président et la finance, dans tout pôle.
Validation et refus : uniquement par le valideur attendu (`jini.policies.expenses`), refus motivé.
Chaque validation et chaque refus sont inscrits dans la chaîne « validations ».
"""

import logging
import uuid
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import ColumnElement, or_, select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.budgets.service import over_budget
from jini.capital.amounts import Currency, to_xaf
from jini.capital.notify import notify
from jini.capital.service import holders
from jini.company_settings.service import current as current_settings
from jini.dates import EntryDate, local_day
from jini.db.session import db_session
from jini.expense_requests.service import lock as lock_request
from jini.expense_requests.service import unverified_payee
from jini.expenses.models import (
    Expense,
    ExpenseCategory,
    ExpenseCorrection,
    ExpenseCorrectionDecision,
    ExpenseEvent,
    ExpenseFile,
    ExpensePayment,
)
from jini.expenses.service import (
    CHAIN,
    as_policy,
    circuit_for,
    circuits_for,
    corrected,
    corrections_of,
    departments_of,
    events_of,
    heads_of,
    own_files,
    payments_of,
    threshold,
)
from jini.files.models import StoredFile
from jini.files.routes import FileList, LinkOut, attached, issue_link, serve, take_link
from jini.http.file_response import VerifiedFileResponse
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.mail import NotificationTitle
from jini.organisation.models import Department, PersonProfile
from jini.policies import expense_corrections as correction_policy
from jini.policies import expenses as policy
from jini.policies.common import PolicyDecision

router = APIRouter(tags=["expenses"])
DB = Annotated[Session, Depends(db_session, scope="function")]
logger = logging.getLogger("jini.expenses")
NOT_FOUND = {"code": "expense_not_found", "message": "Dépense introuvable."}


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _clean(value: str) -> str:
    value = " ".join(value.split())
    if len(value) < 3:
        raise ValueError("texte trop court")
    return value


class CategoryIn(BaseModel):
    name: str = Field(max_length=80)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("nom trop court")
        return value


class CategoryOut(BaseModel):
    id: uuid.UUID
    name: str


class DepartmentChoice(BaseModel):
    id: uuid.UUID
    name: str


class ExpenseIn(BaseModel):
    department_id: uuid.UUID
    category_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    currency: Literal["XAF", "EUR"] = "XAF"
    spent_on: EntryDate
    description: str = Field(max_length=500)
    rationale: str = Field(max_length=500)
    paid_by: Literal["company", "employee"]
    # Dépense à venir : échéance de paiement (facultative), jamais avant la date de la dépense.
    due_on: EntryDate | None = None
    file_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)

    @field_validator("description", "rationale")
    @classmethod
    def _text(cls, value: str) -> str:
        return _clean(value)


class ReasonIn(BaseModel):
    reason: str = Field(max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str) -> str:
        return _clean(value)


class CorrectionOut(BaseModel):
    """Écriture liée à une dépense payée au mauvais montant (ADR-0055)."""

    id: uuid.UUID
    difference_xaf: Decimal
    rationale: str
    by: str
    at: datetime
    status: str
    rejection_reason: str | None
    can_decide: bool


class ExpenseOut(BaseModel):
    id: uuid.UUID
    department: str
    category: str
    amount_original: Decimal
    currency: str
    # Montant qui compte, corrections validées comprises ; `initial_xaf` : celui d'avant.
    amount_xaf: Decimal
    initial_xaf: Decimal | None
    spent_on: date
    due_on: date | None
    description: str
    rationale: str
    paid_by: str
    author: str
    mine: bool
    submitted_at: datetime
    status: str
    # Fait dépasser le budget du mois de son pôle : le Président valide aussi (RG-61).
    over_budget: bool
    # Versement d'une demande de dépense ; `advance` : avance de frais, justifiée après l'achat.
    request_id: uuid.UUID | None
    advance: bool
    files: int
    rejection_reason: str | None
    can_decide: bool
    # Validable avec d'autres, d'un seul geste (ADR-0062).
    can_group: bool
    # Paiement (§6.C) : None tant que la dépense n'est pas approuvée.
    payment_status: str | None
    paid_on: date | None
    means: str | None
    # Annulation par la finance, ou par l'auteur avant la fin de la validation (RG-52).
    cancel_reason: str | None
    can_withdraw: bool
    can_settle: bool
    corrections: list[CorrectionOut]
    can_correct: bool


class ExpenseView(BaseModel):
    expenses: list[ExpenseOut]
    categories: list[CategoryOut]
    departments: list[DepartmentChoice]
    can_manage_categories: bool


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(
                PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name
            ).where(PersonProfile.user_id.in_(ids))
        )
    }


def _permissions(db: Session, session: CurrentSession, at: datetime) -> frozenset[Permission]:
    return effective_permissions(
        roles_of(db, session.user_id, at), session.amr, session.passkey_count
    )


def _read_all(db: Session, session: CurrentSession, at: datetime) -> bool:
    return Permission.EXPENSES_READ_ALL in _permissions(db, session, at)


def _visible(db: Session, session: CurrentSession, at: datetime) -> ColumnElement[bool] | None:
    """Filtre de périmètre : ses dépenses, celles des pôles dont il est responsable, ou tout."""
    if _read_all(db, session, at):
        return None
    headed = [
        d for d in departments_of(db, session.user_id, at) if session.user_id in heads_of(db, d, at)
    ]
    return or_(Expense.author_id == session.user_id, Expense.department_id.in_(headed))


def _sees(request: Request, db: Session, session: CurrentSession, expense_id: uuid.UUID) -> bool:
    query = select(Expense.id).where(Expense.id == expense_id)
    scope = _visible(db, session, now(request))
    return db.scalar(query if scope is None else query.where(scope)) is not None


def submit_departments(db: Session, session: CurrentSession, at: datetime) -> list[Department]:
    role_holders = holders(db, at)
    query = select(Department).where(Department.active.is_(True)).order_by(Department.name)
    if session.user_id not in role_holders.presidents | role_holders.finance:
        query = query.where(Department.id.in_(departments_of(db, session.user_id, at)))
    return list(db.scalars(query))


def _out(
    db: Session,
    rows: list[Expense],
    viewer: uuid.UUID,
    at: datetime,
    limit: Decimal | None,
) -> list[ExpenseOut]:
    events = events_of(db, [r.id for r in rows])
    payments = payments_of(db, [r.id for r in rows])
    corrections = corrections_of(db, [r.id for r in rows])
    names = _names(
        db,
        {r.author_id for r in rows}
        | {c.row.proposed_by for found in corrections.values() for c in found},
    )
    departments = {d.id: d.name for d in db.scalars(select(Department))}
    categories = {c.id: c.name for c in db.scalars(select(ExpenseCategory))}
    files: dict[uuid.UUID, int] = {}
    for expense_id in db.scalars(
        select(ExpenseFile.expense_id).where(ExpenseFile.expense_id.in_([r.id for r in rows]))
    ):
        files[expense_id] = files.get(expense_id, 0) + 1
    circuits = circuits_for(db, {r.department_id for r in rows}, at)
    result = []
    for row in rows:
        circuit = circuits[row.department_id]
        current = as_policy(row, events[row.id])
        rejection = next((e.reason for e in events[row.id] if e.kind == "rejected"), None)
        withdrawal = next((e.reason for e in events[row.id] if e.kind == "cancelled"), None)
        payment = payments.get(row.id)
        settled = payment.kind if payment else None
        linked = corrections[row.id]
        amount = corrected(row.amount_xaf, linked)
        paying = policy.payment_status(current, circuit, limit, settled, row.due_on, local_day(at))
        result.append(
            ExpenseOut(
                id=row.id,
                department=departments.get(row.department_id, ""),
                category=categories.get(row.category_id, ""),
                amount_original=row.amount_original,
                currency=row.currency,
                amount_xaf=amount,
                initial_xaf=row.amount_xaf if amount != row.amount_xaf else None,
                spent_on=row.spent_on,
                due_on=row.due_on,
                description=row.description,
                rationale=row.rationale,
                paid_by=row.paid_by,
                author=names.get(row.author_id, ""),
                mine=row.author_id == viewer,
                submitted_at=row.submitted_at,
                status=policy.status(current, circuit, limit).value,
                over_budget=row.over_budget,
                request_id=row.request_id,
                advance=row.purchase_on is not None,
                files=files.get(row.id, 0),
                rejection_reason=rejection,
                can_decide=policy.may_decide(viewer, current, circuit, limit).allowed,
                can_group=policy.may_decide_together(viewer, current, circuit, limit).allowed,
                payment_status=paying.value if paying else None,
                paid_on=payment.paid_on if payment else None,
                means=payment.means if payment else None,
                cancel_reason=payment.reason if payment else withdrawal,
                can_withdraw=policy.may_withdraw(viewer, current, circuit, limit).allowed,
                can_settle=policy.may_settle(viewer, current, circuit, limit, settled).allowed,
                corrections=[
                    CorrectionOut(
                        id=c.row.id,
                        difference_xaf=c.row.difference_xaf,
                        rationale=c.row.rationale,
                        by=names.get(c.row.proposed_by, ""),
                        at=c.row.proposed_at,
                        status=correction_policy.status(
                            c.policy, row.author_id, circuit.presidents
                        ).value,
                        rejection_reason=c.decision.reason if c.decision else None,
                        can_decide=correction_policy.may_decide(
                            viewer, c.policy, row.author_id, circuit.presidents
                        ).allowed,
                    )
                    for c in linked
                ],
                can_correct=correction_policy.may_propose(
                    viewer, row.author_id, circuit.finance, settled, [c.policy for c in linked]
                ).allowed,
            )
        )
    return result


@router.get("/expenses", response_model=ExpenseView)
def expenses(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_READ)],
    db: DB,
    department: Annotated[uuid.UUID | None, Query()] = None,
) -> ExpenseView:
    """`department` réduit la liste à un pôle ; il n'ajoute rien à ce que la personne voit."""
    instant = now(request)
    query = select(Expense).order_by(Expense.submitted_at.desc()).limit(500)
    if department is not None:
        query = query.where(Expense.department_id == department)
    scope = _visible(db, session, instant)
    if scope is not None:
        query = query.where(scope)
    rows = list(db.scalars(query))
    return ExpenseView(
        expenses=_out(db, rows, session.user_id, instant, threshold(current_settings(request, db))),
        categories=[
            CategoryOut(id=c.id, name=c.name)
            for c in db.scalars(select(ExpenseCategory).order_by(ExpenseCategory.name))
        ],
        departments=[
            DepartmentChoice(id=d.id, name=d.name) for d in submit_departments(db, session, instant)
        ],
        can_manage_categories=Permission.EXPENSES_CATEGORIES_MANAGE
        in _permissions(db, session, instant),
    )


@router.post("/expenses/categories", response_model=CategoryOut, status_code=201)
def create_category(
    request: Request,
    body: CategoryIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_CATEGORIES_MANAGE, csrf=True)],
    db: DB,
) -> CategoryOut:
    if db.scalar(select(ExpenseCategory.id).where(ExpenseCategory.name == body.name)):
        raise _refused(409, "category_exists", "Cette catégorie existe déjà.")
    row = ExpenseCategory(name=body.name, created_by=session.user_id, created_at=now(request))
    db.add(row)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="expense_category.created",
        actor_id=session.user_id,
        resource_type="expense_category",
        resource_id=row.id,
        occurred_at=now(request),
        context=_context(request),
    )
    return CategoryOut(id=row.id, name=row.name)


def _notify_expected(
    request: Request, db: Session, rows: list[Expense], at: datetime, limit: Decimal | None
) -> None:
    """Prévient les valideurs attendus, ou alerte en cas de blocage ; un seul mail par personne et
    par sujet, même pour plusieurs dépenses validées ensemble."""
    told: dict[NotificationTitle, set[uuid.UUID]] = {}
    for row in rows:
        title, people = _expected_notice(db, row, at, limit)
        told.setdefault(title, set()).update(people)
    for title, everyone in told.items():
        if everyone:
            notify(db, request.app.state.mail_sender, frozenset(everyone), title)


def _expected_notice(
    db: Session, row: Expense, at: datetime, limit: Decimal | None
) -> tuple[NotificationTitle, frozenset[uuid.UUID]]:
    circuit = circuit_for(db, row.department_id, at)
    current = as_policy(row, events_of(db, [row.id])[row.id])
    state = policy.status(current, circuit, limit)
    overseers = circuit.presidents | circuit.finance
    if state is policy.ExpenseStatus.BLOCKED:
        logger.warning("Dépense bloquée : aucun valideur éligible")
        return NotificationTitle.EXPENSE_BLOCKED, overseers
    if state is policy.ExpenseStatus.APPROVED:
        # Approuvée : la finance la paie, jamais l'auteur ; personne d'autre → alerte.
        payers = policy.payers(current, circuit)
        if payers:
            return NotificationTitle.EXPENSE_TO_PAY, payers
        logger.warning("Paiement bloqué : aucun membre de la finance éligible")
        return NotificationTitle.EXPENSE_PAYMENT_BLOCKED, overseers
    waiting = policy.expected(current, circuit, limit) or frozenset()
    return NotificationTitle.EXPENSE_TO_VALIDATE, waiting


def create_expense(
    request: Request, db: Session, session: CurrentSession, body: ExpenseIn
) -> Expense:
    """Saisie d'une dépense (contrôles, écriture, audit), sans valider la transaction : l'achat
    d'un bien l'appelle dans la même transaction que sa fiche (RG-14)."""
    instant = now(request)
    allowed = {d.id for d in submit_departments(db, session, instant)}
    if body.department_id not in allowed:
        raise _refused(403, "department_refused", "Vous ne saisissez que pour votre pôle.")
    if db.get(ExpenseCategory, body.category_id) is None:
        raise _refused(422, "category_not_found", "Catégorie introuvable.")
    if body.spent_on > local_day(instant):
        raise _refused(422, "expense_in_future", "Une dépense ne peut pas être datée du futur.")
    if body.due_on is not None and body.due_on < body.spent_on:
        raise _refused(422, "expense_due_before", "L'échéance précède la date de la dépense.")
    file_ids = own_files(db, session.user_id, body.file_ids)
    if file_ids is None:
        raise _refused(422, "file_not_found", "Justificatif introuvable.")
    amount_xaf = to_xaf(body.amount, Currency(body.currency))
    row = Expense(
        department_id=body.department_id,
        category_id=body.category_id,
        amount_original=body.amount,
        currency=body.currency,
        amount_xaf=amount_xaf,
        spent_on=body.spent_on,
        due_on=body.due_on,
        description=body.description,
        rationale=body.rationale,
        paid_by=body.paid_by,
        author_id=session.user_id,
        submitted_at=instant,
        over_budget=over_budget(
            db,
            body.department_id,
            [(body.spent_on, amount_xaf)],
            instant,
            current_settings(request, db),
        ),
    )
    db.add(row)
    db.flush()
    for file_id in file_ids:
        db.add(ExpenseFile(expense_id=row.id, file_id=file_id))
    record_event(
        db,
        category=Category.BUSINESS,
        action="expense.submitted",
        actor_id=session.user_id,
        resource_type="expense",
        resource_id=row.id,
        occurred_at=instant,
        after={"department_id": row.department_id, "files": len(file_ids)},
        context=_context(request),
    )
    db.flush()
    return row


def after_submit(request: Request, db: Session, row: Expense) -> Decimal | None:
    """Après la validation de la transaction : prévenir le valideur attendu."""
    limit = threshold(current_settings(request, db))
    _notify_expected(request, db, [row], now(request), limit)
    return limit


@router.post("/expenses", response_model=ExpenseOut, status_code=201)
def submit(
    request: Request,
    body: ExpenseIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUBMIT, csrf=True)],
    db: DB,
) -> ExpenseOut:
    row = create_expense(request, db, session, body)
    db.commit()
    limit = after_submit(request, db, row)
    return _out(db, [row], session.user_id, now(request), limit)[0]


def _decide(
    request: Request,
    db: Session,
    session: CurrentSession,
    expense_id: uuid.UUID,
    kind: Literal["approved", "rejected", "cancelled"],
    reason: str | None,
) -> ExpenseOut:
    instant = now(request)
    limit = threshold(current_settings(request, db))
    rule = policy.may_withdraw if kind == "cancelled" else policy.may_decide
    row = _step(request, db, session, expense_id, kind, reason, instant, limit, rule)
    if kind == "approved":
        _notify_expected(request, db, [row], instant, limit)
    return _out(db, [row], session.user_id, instant, limit)[0]


def _step(
    request: Request,
    db: Session,
    session: CurrentSession,
    expense_id: uuid.UUID,
    kind: Literal["approved", "rejected", "cancelled"],
    reason: str | None,
    instant: datetime,
    limit: Decimal | None,
    rule: Callable[..., PolicyDecision],
) -> Expense:
    """Une étape avant le paiement : le valideur attendu valide ou refuse, l'auteur annule."""
    # Verrou consultatif : deux décisions simultanées sur la même dépense se suivent (ajout seul).
    # Seul le valideur attendu agit (la règle du circuit décide) ; pour tout autre, la dépense
    # hors de son périmètre reste introuvable.
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.expense.{expense_id}"},
    )
    query = select(Expense).where(Expense.id == expense_id)
    row = db.scalar(query)
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    circuit = circuit_for(db, row.department_id, instant)
    current = as_policy(row, events_of(db, [row.id])[row.id])
    decision = rule(session.user_id, current, circuit, limit)
    if not decision.allowed:
        scope = _visible(db, session, instant)
        if scope is not None and db.scalar(query.where(scope)) is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        raise _refused(403, f"expense_{kind}_refused", decision.reason or "Refusé.")
    event = ExpenseEvent(
        expense_id=row.id, kind=kind, actor_id=session.user_id, reason=reason, occurred_at=instant
    )
    db.add(event)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="expense.withdrawn" if kind == "cancelled" else f"expense.{kind}",
        actor_id=session.user_id,
        resource_type="expense",
        resource_id=row.id,
        occurred_at=instant,
        after={"event_id": event.id},
        rationale=reason,
        context=_context(request),
        chain=CHAIN,
    )
    db.flush()
    db.commit()
    return row


class FilesIn(BaseModel):
    file_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)


@router.post("/expenses/{expense_id}/files", response_model=ExpenseOut)
def add_files(
    request: Request,
    expense_id: uuid.UUID,
    body: FilesIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUBMIT, csrf=True)],
    db: DB,
) -> ExpenseOut:
    """Justificatif ajouté après la saisie : par l'auteur, avec ses propres fichiers."""
    instant = now(request)
    row = db.scalar(
        select(Expense).where(Expense.id == expense_id, Expense.author_id == session.user_id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if as_policy(row, events_of(db, [row.id])[row.id]).closed:
        raise _refused(409, "expense_closed", "Dépense refusée ou annulée : rien à ajouter.")
    wanted = set(body.file_ids) - set(
        db.scalars(select(ExpenseFile.file_id).where(ExpenseFile.expense_id == row.id))
    )
    owned = set(
        db.scalars(
            select(StoredFile.id).where(
                StoredFile.id.in_(wanted), StoredFile.uploaded_by == session.user_id
            )
        )
    )
    if owned != wanted:
        raise _refused(422, "file_not_found", "Justificatif introuvable.")
    for file_id in wanted:
        db.add(ExpenseFile(expense_id=row.id, file_id=file_id))
    record_event(
        db,
        category=Category.BUSINESS,
        action="expense.files_added",
        actor_id=session.user_id,
        resource_type="expense",
        resource_id=row.id,
        occurred_at=instant,
        after={"files": len(wanted)},
        context=_context(request),
    )
    db.flush()
    return _out(db, [row], session.user_id, instant, threshold(current_settings(request, db)))[0]


@router.get("/expenses/{expense_id}/files", response_model=FileList)
def expense_files(
    request: Request,
    expense_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_READ)],
    db: DB,
) -> FileList:
    """Justificatifs de la fiche, pour qui voit la fiche."""
    if not _sees(request, db, session, expense_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return attached(db, select(ExpenseFile.file_id).where(ExpenseFile.expense_id == expense_id))


@router.post("/expenses/{expense_id}/files/{file_id}/link", response_model=LinkOut)
def expense_file_link(
    request: Request,
    expense_id: uuid.UUID,
    file_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_READ, csrf=True)],
    db: DB,
) -> LinkOut:
    joined = db.scalar(
        select(ExpenseFile.id).where(
            ExpenseFile.expense_id == expense_id, ExpenseFile.file_id == file_id
        )
    )
    if joined is None or not _sees(request, db, session, expense_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return issue_link(request, db, session.user_id, file_id, "/api/expenses/files/download")


@router.get("/expenses/files/download/{token}", response_class=VerifiedFileResponse)
def expense_file_download(
    request: Request,
    token: str,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_READ)],
    db: DB,
) -> VerifiedFileResponse:
    """Le périmètre est revérifié ici : un droit retiré depuis la création du lien suffit à fermer
    l'accès."""
    link = take_link(request, db, session.user_id, token)
    owners = db.scalars(select(ExpenseFile.expense_id).where(ExpenseFile.file_id == link.file_id))
    row = db.get(StoredFile, link.file_id)
    if row is None or not any(_sees(request, db, session, owner) for owner in owners):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return serve(request, db, session.user_id, link, row)


@router.post("/expenses/{expense_id}/approve", response_model=ExpenseOut)
def approve(
    request: Request,
    expense_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_VALIDATE, csrf=True)],
    db: DB,
) -> ExpenseOut:
    return _decide(request, db, session, expense_id, "approved", None)


class SelectionIn(BaseModel):
    expense_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class RefusedOne(BaseModel):
    id: uuid.UUID
    reason: str


class SelectionOut(BaseModel):
    approved: list[uuid.UUID]
    refused: list[RefusedOne]


@router.post("/expenses/approvals", response_model=SelectionOut)
def approve_selection(
    request: Request,
    body: SelectionIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_VALIDATE, csrf=True)],
    db: DB,
) -> SelectionOut:
    """Plusieurs dépenses d'un seul geste (ADR-0062) : chacune passe par sa règle et laisse sa
    propre trace ; un refus n'arrête pas les autres."""
    instant = now(request)
    limit = threshold(current_settings(request, db))
    approved: list[Expense] = []
    refused = []
    for expense_id in dict.fromkeys(body.expense_ids):
        try:
            approved.append(
                _step(
                    request,
                    db,
                    session,
                    expense_id,
                    "approved",
                    None,
                    instant,
                    limit,
                    policy.may_decide_together,
                )
            )
        except HTTPException as exc:
            # Rend le verrou de cette dépense ; les précédentes sont déjà enregistrées.
            db.rollback()
            detail: Any = exc.detail
            refused.append(RefusedOne(id=expense_id, reason=detail["message"]))
    _notify_expected(request, db, approved, instant, limit)
    return SelectionOut(approved=[row.id for row in approved], refused=refused)


@router.post("/expenses/{expense_id}/reject", response_model=ExpenseOut)
def reject(
    request: Request,
    expense_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_VALIDATE, csrf=True)],
    db: DB,
) -> ExpenseOut:
    return _decide(request, db, session, expense_id, "rejected", body.reason)


@router.post("/expenses/{expense_id}/withdraw", response_model=ExpenseOut)
def withdraw(
    request: Request,
    expense_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUBMIT, csrf=True)],
    db: DB,
) -> ExpenseOut:
    """L'auteur annule sa dépense pas encore validée (RG-52) : rien n'est effacé."""
    return _decide(request, db, session, expense_id, "cancelled", body.reason)


class PayIn(BaseModel):
    paid_on: EntryDate
    # Référence du virement ou du reçu (jamais un RIB), pour le rapprochement à venir.
    reference: str | None = Field(default=None, max_length=100)
    means: Literal["transfer", "mobile_money", "card", "cash"] | None = None

    @field_validator("reference")
    @classmethod
    def _reference(cls, value: str | None) -> str | None:
        return _clean(value) if value else None


def refuse_payment(request: Request, db: Session, row: Expense) -> None:
    """Ce qui empêche de payer une dépense approuvée, quel que soit le payeur."""
    # « Pas de paiement sans saisie » (SPEC lot 3, réglable) : un justificatif joint d'abord. Une
    # avance de frais se justifie après l'achat.
    if (
        row.purchase_on is None
        and current_settings(request, db).payment_requires_receipt
        and db.scalar(select(ExpenseFile.file_id).where(ExpenseFile.expense_id == row.id)) is None
    ):
        raise _refused(409, "expense_receipt_required", "Joignez le justificatif avant de payer.")
    if unverified_payee(db, row):
        raise _refused(
            409, "payee_to_verify", "La finance vérifie d'abord les coordonnées du bénéficiaire."
        )


def _settle(
    request: Request,
    db: Session,
    session: CurrentSession,
    expense_id: uuid.UUID,
    kind: Literal["paid", "cancelled"],
    paid_on: date | None,
    reference: str | None,
    reason: str | None,
    means: str | None = None,
) -> ExpenseOut:
    """Marquer payée ou annuler : la finance, jamais l'auteur, une seule fois (policies)."""
    instant = now(request)
    limit = threshold(current_settings(request, db))
    # Versement d'une demande : le verrou de la demande d'abord, partout dans cet ordre.
    parent = db.scalar(select(Expense.request_id).where(Expense.id == expense_id))
    if parent is not None:
        lock_request(db, parent)
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.expense.{expense_id}"},
    )
    query = select(Expense).where(Expense.id == expense_id)
    row = db.scalar(query)
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    circuit = circuit_for(db, row.department_id, instant)
    current = as_policy(row, events_of(db, [row.id])[row.id])
    payment = payments_of(db, [row.id]).get(row.id)
    settled = payment.kind if payment else None
    decision = policy.may_settle(session.user_id, current, circuit, limit, settled)
    if not decision.allowed:
        scope = _visible(db, session, instant)
        if scope is not None and db.scalar(query.where(scope)) is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        raise _refused(
            403 if settled is None else 409, f"expense_{kind}_refused", decision.reason or "Refusé."
        )
    if kind == "paid" and paid_on is not None and paid_on > local_day(instant):
        raise _refused(422, "expense_paid_on_future", "Date de paiement dans le futur.")
    if kind == "paid":
        refuse_payment(request, db, row)
    entry = ExpensePayment(
        expense_id=row.id,
        kind=kind,
        paid_on=paid_on,
        reference=reference,
        means=means,
        reason=reason,
        actor_id=session.user_id,
        occurred_at=instant,
    )
    db.add(entry)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action=f"expense.{kind}",
        actor_id=session.user_id,
        resource_type="expense",
        resource_id=row.id,
        occurred_at=instant,
        after={"payment_id": entry.id},
        rationale=reason,
        context=_context(request),
        chain=CHAIN,
    )
    db.flush()
    db.commit()
    return _out(db, [row], session.user_id, instant, limit)[0]


@router.post("/expenses/{expense_id}/pay", response_model=ExpenseOut)
def pay(
    request: Request,
    expense_id: uuid.UUID,
    body: PayIn,
    session: Annotated[
        CurrentSession, requires(Permission.EXPENSES_PAY, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ExpenseOut:
    return _settle(
        request, db, session, expense_id, "paid", body.paid_on, body.reference, None, body.means
    )


@router.post("/expenses/{expense_id}/cancel", response_model=ExpenseOut)
def cancel(
    request: Request,
    expense_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[
        CurrentSession, requires(Permission.EXPENSES_PAY, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ExpenseOut:
    return _settle(request, db, session, expense_id, "cancelled", None, None, body.reason)


# --- Correction d'une dépense payée (ADR-0055) ---


class CorrectionIn(BaseModel):
    # Le montant exact ; Jini calcule la différence. Zéro : rien n'aurait dû être payé.
    amount_xaf: Decimal = Field(ge=0, max_digits=18, decimal_places=0)
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _clean(value)


def _locked(
    db: Session, session: CurrentSession, expense_id: uuid.UUID, at: datetime
) -> tuple[Expense, policy.Circuit]:
    """La dépense, si la personne la voit, sous le verrou de ses paiements."""
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.expense.{expense_id}"},
    )
    query = select(Expense).where(Expense.id == expense_id)
    scope = _visible(db, session, at)
    row = db.scalar(query if scope is None else query.where(scope))
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row, circuit_for(db, row.department_id, at)


@router.post("/expenses/{expense_id}/corrections", response_model=ExpenseOut, status_code=201)
def propose_correction(
    request: Request,
    expense_id: uuid.UUID,
    body: CorrectionIn,
    session: Annotated[
        CurrentSession, requires(Permission.EXPENSES_PAY, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ExpenseOut:
    """La finance propose ; la dépense payée reste telle quelle."""
    instant = now(request)
    row, circuit = _locked(db, session, expense_id, instant)
    payment = payments_of(db, [row.id]).get(row.id)
    linked = corrections_of(db, [row.id])[row.id]
    decision = correction_policy.may_propose(
        session.user_id,
        row.author_id,
        circuit.finance,
        payment.kind if payment else None,
        [c.policy for c in linked],
    )
    if not decision.allowed:
        raise _refused(409, "expense_correction_refused", decision.reason or "Refusé.")
    difference = correction_policy.difference(corrected(row.amount_xaf, linked), body.amount_xaf)
    if difference is None:
        raise _refused(422, "expense_correction_same", "Ce montant est déjà celui de la dépense.")
    entry = ExpenseCorrection(
        expense_id=row.id,
        difference_xaf=difference,
        rationale=body.rationale,
        proposed_by=session.user_id,
        proposed_at=instant,
    )
    db.add(entry)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="expense.correction_proposed",
        actor_id=session.user_id,
        resource_type="expense",
        resource_id=row.id,
        occurred_at=instant,
        after={"correction_id": entry.id},
        rationale=body.rationale,
        context=_context(request),
        chain=CHAIN,
    )
    db.commit()
    proposed = correction_policy.Correction(session.user_id, difference)
    waiting = correction_policy.validators(proposed, row.author_id, circuit.presidents)
    if not waiting:
        logger.warning("Correction bloquée : aucun valideur éligible")
    notify(
        db,
        request.app.state.mail_sender,
        waiting or circuit.presidents | circuit.finance,
        NotificationTitle.EXPENSE_CORRECTION_TO_VALIDATE
        if waiting
        else NotificationTitle.EXPENSE_BLOCKED,
    )
    limit = threshold(current_settings(request, db))
    return _out(db, [row], session.user_id, instant, limit)[0]


def _decide_correction(
    request: Request,
    db: Session,
    session: CurrentSession,
    expense_id: uuid.UUID,
    correction_id: uuid.UUID,
    kind: Literal["approved", "rejected"],
    reason: str | None,
) -> ExpenseOut:
    instant = now(request)
    row, circuit = _locked(db, session, expense_id, instant)
    # Cherchée parmi celles de cette dépense : jamais celle d'une autre.
    linked = corrections_of(db, [row.id])[row.id]
    found = next((c for c in linked if c.row.id == correction_id), None)
    if found is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    decision = correction_policy.may_decide(
        session.user_id, found.policy, row.author_id, circuit.presidents
    )
    if not decision.allowed:
        raise _refused(
            409 if found.decision else 403,
            "expense_correction_refused",
            decision.reason or "Refusé.",
        )
    db.add(
        ExpenseCorrectionDecision(
            correction_id=correction_id,
            kind=kind,
            reason=reason,
            actor_id=session.user_id,
            occurred_at=instant,
        )
    )
    record_event(
        db,
        category=Category.BUSINESS,
        action=f"expense.correction_{kind}",
        actor_id=session.user_id,
        resource_type="expense",
        resource_id=row.id,
        occurred_at=instant,
        after={"correction_id": correction_id},
        rationale=reason,
        context=_context(request),
        chain=CHAIN,
    )
    db.commit()
    limit = threshold(current_settings(request, db))
    return _out(db, [row], session.user_id, instant, limit)[0]


@router.post(
    "/expenses/{expense_id}/corrections/{correction_id}/approve", response_model=ExpenseOut
)
def approve_correction(
    request: Request,
    expense_id: uuid.UUID,
    correction_id: uuid.UUID,
    session: Annotated[
        CurrentSession, requires(Permission.EXPENSES_VALIDATE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ExpenseOut:
    return _decide_correction(request, db, session, expense_id, correction_id, "approved", None)


@router.post("/expenses/{expense_id}/corrections/{correction_id}/reject", response_model=ExpenseOut)
def reject_correction(
    request: Request,
    expense_id: uuid.UUID,
    correction_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[
        CurrentSession, requires(Permission.EXPENSES_VALIDATE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ExpenseOut:
    return _decide_correction(
        request, db, session, expense_id, correction_id, "rejected", body.reason
    )


class SummaryLine(BaseModel):
    period: date
    department: str
    category: str
    total_xaf: Decimal


class LargeExpense(BaseModel):
    """Grosse dépense approuvée, vue par un associé extérieur : sans auteur, justificatif ni RIB."""

    spent_on: date
    department: str
    category: str
    amount_xaf: Decimal
    description: str
    rationale: str


class ExpenseSummary(BaseModel):
    threshold_xaf: Decimal
    totals: list[SummaryLine]
    large: list[LargeExpense]


@router.get("/expenses/summary", response_model=ExpenseSummary)
def summary(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUMMARY)],
    db: DB,
) -> ExpenseSummary:
    """RG-17 (ADR-0032) : dépenses **approuvées** seulement, totaux par mois, pôle et catégorie,
    et détail au-dessus du seuil."""
    instant = now(request)
    settings = current_settings(request, db)
    limit = threshold(settings)
    detail_from: Decimal = settings.expense_shareholder_detail_xaf
    rows = list(db.scalars(select(Expense).order_by(Expense.spent_on.desc())))
    events = events_of(db, [r.id for r in rows])
    corrections = corrections_of(db, [r.id for r in rows])
    departments = {d.id: d.name for d in db.scalars(select(Department))}
    categories = {c.id: c.name for c in db.scalars(select(ExpenseCategory))}
    circuits = circuits_for(db, {r.department_id for r in rows}, instant)
    totals: dict[tuple[date, str, str], Decimal] = {}
    large: list[LargeExpense] = []
    for row in rows:
        current = as_policy(row, events[row.id])
        if policy.status(current, circuits[row.department_id], limit) is not (
            policy.ExpenseStatus.APPROVED
        ):
            continue
        department = departments.get(row.department_id, "")
        category = categories.get(row.category_id, "")
        key = (row.spent_on.replace(day=1), department, category)
        amount = corrected(row.amount_xaf, corrections[row.id])
        totals[key] = totals.get(key, Decimal(0)) + amount
        if amount > detail_from:
            large.append(
                LargeExpense(
                    spent_on=row.spent_on,
                    department=department,
                    category=category,
                    amount_xaf=amount,
                    description=row.description,
                    rationale=row.rationale,
                )
            )
    return ExpenseSummary(
        threshold_xaf=detail_from,
        totals=[
            SummaryLine(period=k[0], department=k[1], category=k[2], total_xaf=v)
            for k, v in sorted(totals.items(), key=lambda item: item[0], reverse=True)
        ],
        large=large,
    )
