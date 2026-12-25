"""Demandes de dépense (SPEC §5.3, §6.C, ADR-0066) : demander, accorder, verser, clôturer.

Périmètre, comme les dépenses : ses demandes et celles faites pour soi, celles des pôles dont on
est responsable, tout pour le Président, la finance et les fondateurs. Seul le valideur attendu
accorde, refuse ou prolonge ; seule la finance paie et clôture, jamais pour elle-même. Chaque étape
s'inscrit dans la chaîne « validations ».
"""

import logging
import uuid
from dataclasses import replace
from datetime import date, datetime
from decimal import ROUND_DOWN, Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import Select, select, text
from sqlalchemy.orm import Session

from jini.assets.models import Asset
from jini.assets.routes import may_declare_for
from jini.audit.journal import Category, record_event
from jini.budgets.service import first_day, over_budget, room
from jini.capital.amounts import Currency, to_xaf
from jini.capital.notify import notify
from jini.capital.program_models import InvestmentProgram, ProgramPhase
from jini.commitments.models import Commitment, CommitmentAmount
from jini.company_settings.service import current as current_settings
from jini.dates import EntryDate, local_day
from jini.db.session import db_session
from jini.expense_requests.models import (
    ExpenseRequest,
    ExpenseRequestEvent,
    ExpenseRequestFile,
    ExpenseRequestInstallment,
)
from jini.expense_requests.payees import context_of, refused
from jini.expense_requests.service import (
    PATH,
    Linked,
    State,
    find_visible,
    lock,
    payees,
    rights_of,
    state_of,
    states,
    visible,
)
from jini.expenses.models import (
    Expense,
    ExpenseCategory,
    ExpenseCorrection,
    ExpenseEvent,
    ExpenseFile,
    ExpensePayment,
)
from jini.expenses.routes import refuse_payment, submit_departments
from jini.expenses.service import CHAIN, own_files
from jini.files.models import StoredFile
from jini.files.routes import FileList, LinkOut, attached, issue_link, serve, take_link
from jini.http.file_response import VerifiedFileResponse
from jini.identity.models import User
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.mail import NotificationTitle
from jini.objectives.models import Objective
from jini.objectives.routes import visible_objectives
from jini.organisation.models import Department, PersonProfile
from jini.policies import expense_requests as policy
from jini.policies import expenses as expense_policy
from jini.policies.common import PolicyDecision

router = APIRouter(tags=["expense-requests"])
DB = Annotated[Session, Depends(db_session, scope="function")]
logger = logging.getLogger("jini.expense_requests")
NOT_FOUND = {"code": "expense_request_not_found", "message": "Demande introuvable."}
MISSING_FILE = ("file_not_found", "Fichier introuvable.")
ZERO = Decimal(0)
Means = Literal["transfer", "mobile_money", "card", "cash"]


def _clean(value: str) -> str:
    value = " ".join(value.split())
    if len(value) < 3:
        raise ValueError("texte trop court")
    return value


# --- Ce qu'on envoie ---


class InstallmentIn(BaseModel):
    due_on: EntryDate
    # L'un ou l'autre : un montant, ou une part de la demande.
    amount: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    percent: int | None = Field(default=None, ge=1, le=99)

    @model_validator(mode="after")
    def _one(self) -> "InstallmentIn":
        if (self.amount is None) == (self.percent is None):
            raise ValueError("un montant ou un pourcentage")
        return self


class ShareIn(BaseModel):
    """Part payée par un autre pôle : une seconde demande, liée."""

    department_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)


class RequestIn(BaseModel):
    department_id: uuid.UUID
    category_id: uuid.UUID
    description: str = Field(max_length=500)
    rationale: str = Field(max_length=500)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    currency: Literal["XAF", "EUR"] = "XAF"
    wanted_on: EntryDate
    funding: Literal["company", "advance", "refund"]
    beneficiary_id: uuid.UUID | None = None
    payee_id: uuid.UUID | None = None
    conflict_id: uuid.UUID | None = None
    conflict_reason: str | None = Field(default=None, max_length=200)
    objective_id: uuid.UUID | None = None
    program_id: uuid.UUID | None = None
    phase_id: uuid.UUID | None = None
    periodicity: Literal["monthly", "quarterly", "yearly"] | None = None
    durable: bool = False
    installments: list[InstallmentIn] = Field(
        default_factory=list, max_length=policy.MAX_INSTALLMENTS
    )
    share: ShareIn | None = None
    file_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)

    @field_validator("description", "rationale")
    @classmethod
    def _text(cls, value: str) -> str:
        return _clean(value)

    @field_validator("conflict_reason")
    @classmethod
    def _link(cls, value: str | None) -> str | None:
        return _clean(value) if value else None

    @model_validator(mode="after")
    def _shape(self) -> "RequestIn":
        if self.beneficiary_id and self.payee_id:
            raise ValueError("un seul bénéficiaire")
        if (self.conflict_id is None) != (self.conflict_reason is None):
            raise ValueError("un lien déclaré dit avec qui, et lequel")
        if self.phase_id and not self.program_id:
            raise ValueError("un poste appartient à un programme")
        if self.periodicity and (self.funding != "company" or self.installments or self.share):
            raise ValueError("un abonnement est payé par l'entreprise, à chaque échéance")
        if self.share and (self.installments or self.share.department_id == self.department_id):
            raise ValueError("un partage se fait avec un autre pôle, sans échéancier")
        if self.share and self.share.amount >= self.amount:
            raise ValueError("la part de l'autre pôle est inférieure au montant")
        return self


class ReasonIn(BaseModel):
    reason: str = Field(max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str) -> str:
        return _clean(value)


class SurplusIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _clean(value)


class PayNowIn(BaseModel):
    paid_on: EntryDate
    reference: str | None = Field(default=None, max_length=100)
    means: Means | None = None

    @field_validator("reference")
    @classmethod
    def _reference(cls, value: str | None) -> str | None:
        return _clean(value) if value else None


class PaymentIn(BaseModel):
    """Un versement : facture reçue, achat à rembourser, acompte ou avance."""

    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    spent_on: EntryDate
    # Obligatoire au-dessus du montant accordé.
    rationale: str | None = Field(default=None, max_length=500)
    file_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    # La finance paie dans le même geste.
    pay: PayNowIn | None = None

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str | None) -> str | None:
        return _clean(value) if value else None


class JustifyIn(BaseModel):
    spent_xaf: Decimal = Field(ge=0, max_digits=18, decimal_places=0)
    purchased_on: EntryDate
    file_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)


class ReturnIn(BaseModel):
    returned_on: EntryDate
    reference: str | None = Field(default=None, max_length=100)

    @field_validator("reference")
    @classmethod
    def _reference(cls, value: str | None) -> str | None:
        return _clean(value) if value else None


class CloseIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str | None) -> str | None:
        return _clean(value) if value else None


# --- Ce qu'on montre ---


class InstallmentOut(BaseModel):
    due_on: date
    amount_xaf: Decimal


class PaymentOut(BaseModel):
    expense_id: uuid.UUID
    amount_xaf: Decimal
    rationale: str
    spent_on: date
    # « to_pay », « paid » ou « cancelled ».
    status: str
    paid_on: date | None
    # Enregistrement du paiement, ou du versement qui l'attend : pour la frise.
    at: datetime
    means: str | None
    files: int


class StepOut(BaseModel):
    """Une étape de la frise."""

    kind: str
    by: str | None
    at: datetime
    reason: str | None
    until: date | None
    spent_xaf: Decimal | None


class SurplusOut(BaseModel):
    id: uuid.UUID
    amount_xaf: Decimal
    rationale: str
    status: str


class PayeeBrief(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    status: str


class RequestOut(BaseModel):
    id: uuid.UUID
    description: str
    rationale: str
    department_id: uuid.UUID
    department: str
    category: str
    amount_original: Decimal
    currency: str
    amount_xaf: Decimal
    # Accordé, surplus compris ; payé ; reste à dépenser ; plafond avec la marge.
    granted_xaf: Decimal
    paid_xaf: Decimal
    left_xaf: Decimal
    ceiling_xaf: Decimal
    to_return_xaf: Decimal
    missing_xaf: Decimal
    wanted_on: date
    funding: str
    beneficiary_id: uuid.UUID | None
    beneficiary: str | None
    payee: PayeeBrief | None
    conflict: str | None
    conflict_reason: str | None
    objective: str | None
    program: str | None
    phase: str | None
    periodicity: str | None
    durable: bool
    author: str
    mine: bool
    submitted_at: datetime
    status: str
    over_budget: bool
    until: date | None
    quotes: int
    receipts: int
    installments: list[InstallmentOut]
    payments: list[PaymentOut]
    steps: list[StepOut]
    surpluses: list[SurplusOut]
    surplus_of_id: uuid.UUID | None
    # Même achat, payé par un autre pôle.
    shared_with: list[uuid.UUID]
    commitment_id: uuid.UUID | None
    # Pour la finance : quand verser la suite ; vide si rien ne l'attend.
    pay_by: date | None
    can_decide: bool
    can_withdraw: bool
    can_add: bool
    can_pay: bool
    can_justify: bool
    can_return: bool
    can_close: bool
    can_extend: bool
    can_ask_more: bool
    # Achat durable clôturé, sans fiche de patrimoine encore, et cette personne peut la créer.
    can_make_asset: bool


class RequestView(BaseModel):
    requests: list[RequestOut]


class Choice(BaseModel):
    id: uuid.UUID
    name: str


class ProgramChoice(Choice):
    phases: list[Choice]


class Choices(BaseModel):
    """Listes du formulaire, demandées à son ouverture."""

    people: list[Choice]
    departments: list[Choice]
    objectives: list[Choice]
    programs: list[ProgramChoice]
    margin_percent: int
    deposit_max_percent: int
    expiry_days: int


class RoomOut(BaseModel):
    """Budget du pôle ce mois-là ; vide si aucun budget n'est fixé."""

    budget_xaf: Decimal | None
    left_xaf: Decimal | None


def _names(db: Session) -> dict[uuid.UUID, str]:
    return {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
        )
    }


def shown_status(state: State, parent_closed: bool, today: date) -> str:
    """Un surplus n'a pas de versements à lui : il est accordé, puis clôturé avec sa demande."""
    if state.row.surplus_of_id is None:
        return policy.status(state.policy, today).value
    decided = state.decided
    if decided is expense_policy.ExpenseStatus.APPROVED and parent_closed:
        return policy.RequestStatus.CLOSED.value
    return decided.value


def _payment_status(item: Linked) -> str:
    return item.settled or "to_pay"


def _out(
    request: Request,
    db: Session,
    session: CurrentSession,
    rows: list[ExpenseRequest],
    at: datetime,
) -> list[RequestOut]:
    if not rows:
        return []
    settings = current_settings(request, db)
    viewer = session.user_id
    today = local_day(at)
    rights = rights_of(db, session, at)
    parents = {r.surplus_of_id for r in rows if r.surplus_of_id} - {r.id for r in rows}
    extra = (
        list(db.scalars(select(ExpenseRequest).where(ExpenseRequest.id.in_(parents))))
        if parents
        else []
    )
    found = states(db, [*rows, *extra], at, settings)
    names = _names(db)
    departments = {d.id: d.name for d in db.scalars(select(Department))}
    categories = {c.id: c.name for c in db.scalars(select(ExpenseCategory))}
    known = payees(db, {r.payee_id for r in rows if r.payee_id})
    titles: dict[uuid.UUID, str] = {}
    for column, table_id, label in (
        ("objective_id", Objective.id, Objective.title),
        ("program_id", InvestmentProgram.id, InvestmentProgram.name),
        ("phase_id", ProgramPhase.id, ProgramPhase.name),
    ):
        wanted = {getattr(r, column) for r in rows} - {None}
        if wanted:
            titles |= {
                key: str(name)
                for key, name in db.execute(select(table_id, label).where(table_id.in_(wanted)))
            }
    groups = {r.linked_to_id or r.id for r in rows}
    shared: dict[uuid.UUID, list[uuid.UUID]] = {}
    for member, first in db.execute(
        select(ExpenseRequest.id, ExpenseRequest.linked_to_id).where(
            ExpenseRequest.linked_to_id.in_(groups)
        )
    ):
        if first is not None:
            shared.setdefault(first, [first]).append(member)
    durable = [r for r in rows if r.durable]
    with_asset: set[uuid.UUID | None] = set()
    if durable:
        with_asset = set(
            db.scalars(
                select(Expense.request_id)
                .join(Asset, Asset.expense_id == Expense.id)
                .where(Expense.request_id.in_([r.id for r in durable]))
            )
        )
    declares = {
        d: may_declare_for(request, db, session, d, at) for d in {r.department_id for r in durable}
    }
    result = []
    for row in rows:
        state = found[row.id]
        current = state.policy
        parent = found.get(row.surplus_of_id) if row.surplus_of_id else None
        status = shown_status(state, bool(parent and parent.policy.closed), today)
        is_open = row.surplus_of_id is None and status in policy.OPEN
        mine = row.author_id == viewer
        concerned = mine or row.beneficiary_id == viewer
        pays = viewer in state.payers and Permission.EXPENSES_PAY in rights
        first_group = row.linked_to_id or row.id
        payee = known.get(row.payee_id) if row.payee_id else None
        result.append(
            RequestOut(
                id=row.id,
                description=row.description,
                rationale=row.rationale,
                department_id=row.department_id,
                department=departments.get(row.department_id, ""),
                category=categories.get(row.category_id, ""),
                amount_original=row.amount_original,
                currency=row.currency,
                amount_xaf=row.amount_xaf,
                granted_xaf=current.granted_xaf
                if status in policy.OPEN or status in ("closed", "expired")
                else ZERO,
                paid_xaf=current.paid_xaf,
                left_xaf=policy.engaged(current, today) if row.surplus_of_id is None else ZERO,
                ceiling_xaf=policy.ceiling(
                    current.granted_xaf, settings.expense_request_margin_percent
                ),
                to_return_xaf=current.to_return_xaf if is_open else ZERO,
                missing_xaf=current.missing_xaf if is_open else ZERO,
                wanted_on=row.wanted_on,
                funding=row.funding,
                beneficiary_id=row.beneficiary_id,
                beneficiary=names.get(row.beneficiary_id) if row.beneficiary_id else None,
                payee=PayeeBrief(
                    id=payee.row.id,
                    name=payee.row.name,
                    kind=payee.row.kind,
                    status=payee.status.value,
                )
                if payee
                else None,
                conflict=names.get(row.conflict_id) if row.conflict_id else None,
                conflict_reason=row.conflict_reason,
                objective=titles.get(row.objective_id) if row.objective_id else None,
                program=titles.get(row.program_id) if row.program_id else None,
                phase=titles.get(row.phase_id) if row.phase_id else None,
                periodicity=row.periodicity,
                durable=row.durable,
                author=names.get(row.author_id, ""),
                mine=mine,
                submitted_at=row.submitted_at,
                status=status,
                over_budget=row.over_budget,
                until=current.until if is_open and not current.live else None,
                quotes=state.quotes,
                receipts=state.receipts,
                installments=[
                    InstallmentOut(due_on=i.due_on, amount_xaf=i.amount_xaf)
                    for i in state.installments
                ],
                payments=[
                    PaymentOut(
                        expense_id=p.row.id,
                        amount_xaf=p.amount_xaf,
                        rationale=p.row.rationale,
                        spent_on=p.row.spent_on,
                        status=_payment_status(p),
                        paid_on=p.payment.paid_on if p.payment else None,
                        at=p.payment.occurred_at if p.payment else p.row.submitted_at,
                        means=p.payment.means if p.payment else None,
                        files=p.files,
                    )
                    for p in state.linked
                ],
                steps=[
                    StepOut(
                        kind=e.kind,
                        by=names.get(e.actor_id) if e.actor_id else None,
                        at=e.occurred_at,
                        reason=e.reason,
                        until=e.until,
                        spent_xaf=e.spent_xaf,
                    )
                    for e in state.events
                ],
                surpluses=[
                    SurplusOut(
                        id=s.row.id,
                        amount_xaf=s.row.amount_xaf,
                        rationale=s.row.rationale,
                        status=shown_status(s, current.closed, today),
                    )
                    for s in state.surpluses
                ],
                surplus_of_id=row.surplus_of_id,
                shared_with=[m for m in shared.get(first_group, []) if m != row.id],
                commitment_id=state.commitment_id,
                can_decide=_may_decide(viewer, state).allowed,
                can_withdraw=_may_withdraw(viewer, state, today).allowed,
                can_add=is_open
                and row.funding != "advance"
                and (concerned or pays)
                and current.used_xaf
                < policy.ceiling(current.granted_xaf, settings.expense_request_margin_percent),
                pay_by=state.pay_by(today) if pays else None,
                can_pay=is_open
                and pays
                and current.to_return_xaf == 0
                and (
                    current.missing_xaf > 0
                    if current.justified_xaf is not None
                    else current.used_xaf < current.granted_xaf
                ),
                can_justify=is_open and concerned and policy.may_justify(current, today).allowed,
                can_return=is_open
                and pays
                and policy.may_return(viewer, state.payers, current).allowed,
                can_close=is_open
                and pays
                and policy.may_close(viewer, state.payers, current, "oui", today).allowed,
                can_extend=row.surplus_of_id is None
                and policy.may_extend(viewer, state.extenders, current, today).allowed,
                can_ask_more=is_open and mine and not current.surplus_waiting,
                can_make_asset=row.durable
                and status == "closed"
                and row.surplus_of_id is None
                and current.paid_xaf > 0
                and row.id not in with_asset
                and declares[row.department_id],
            )
        )
    return result


def _may_decide(actor: uuid.UUID, state: State) -> PolicyDecision:
    return expense_policy.may_decide(actor, state.decision, state.circuit, state.limit)


def _may_withdraw(actor: uuid.UUID, state: State, today: date) -> PolicyDecision:
    if state.row.surplus_of_id is not None:
        # Un surplus accordé fait partie de sa demande : il ne s'annule plus seul.
        return expense_policy.may_withdraw(actor, state.decision, state.circuit, state.limit)
    return policy.may_withdraw(actor, state.row.author_id, state.policy, today)


# --- Lecture ---


def _found(
    db: Session, session: CurrentSession, request_id: uuid.UUID, at: datetime
) -> ExpenseRequest:
    """La demande, si la personne la voit ; sinon introuvable."""
    row = find_visible(db, session, request_id, at)
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row


@router.get("/expense-requests", response_model=RequestView)
def list_requests(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_READ)],
    db: DB,
) -> RequestView:
    instant = now(request)
    query = visible(db, session, instant).order_by(ExpenseRequest.submitted_at.desc()).limit(500)
    return RequestView(requests=_out(request, db, session, list(db.scalars(query)), instant))


@router.get("/expense-requests/choices", response_model=Choices)
def choices(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUBMIT)],
    db: DB,
) -> Choices:
    instant = now(request)
    settings = current_settings(request, db)
    names = _names(db)
    active = db.scalars(select(User.id).where(User.status == "active", User.id != session.user_id))
    return Choices(
        people=sorted(
            (Choice(id=uid, name=names[uid]) for uid in active if uid in names),
            key=lambda c: c.name,
        ),
        departments=[
            Choice(id=d.id, name=d.name)
            for d in db.scalars(
                select(Department).where(Department.active.is_(True)).order_by(Department.name)
            )
        ],
        objectives=[Choice(id=o.id, name=o.title) for o in _objectives(db, session, instant)],
        programs=_programs(db, session, instant),
        margin_percent=settings.expense_request_margin_percent,
        deposit_max_percent=settings.expense_request_deposit_max_percent,
        expiry_days=settings.expense_request_expiry_days,
    )


def _objectives(db: Session, session: CurrentSession, at: datetime) -> list[Objective]:
    if Permission.OBJECTIVES_USE not in rights_of(db, session, at):
        return []
    return visible_objectives(db, session, at)


def _programs(db: Session, session: CurrentSession, at: datetime) -> list[ProgramChoice]:
    """Programmes d'investissement : pour qui les voit déjà dans le module Capital."""
    if Permission.CAPITAL_READ_OWN not in rights_of(db, session, at):
        return []
    phases: dict[uuid.UUID, list[Choice]] = {}
    for phase in db.scalars(select(ProgramPhase).order_by(ProgramPhase.position)):
        phases.setdefault(phase.program_id, []).append(Choice(id=phase.id, name=phase.name))
    return [
        ProgramChoice(id=p.id, name=p.name, phases=phases.get(p.id, []))
        for p in db.scalars(select(InvestmentProgram).order_by(InvestmentProgram.name))
    ]


@router.get("/expense-requests/room", response_model=RoomOut)
def budget_room(
    request: Request,
    department_id: Annotated[uuid.UUID, Query()],
    month: Annotated[EntryDate, Query()],
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUBMIT)],
    db: DB,
) -> RoomOut:
    """Budget restant du pôle, pour qui y demande une dépense : ce qui est dépensé, engagé ou en
    attente est déjà retiré."""
    instant = now(request)
    if department_id not in {d.id for d in submit_departments(db, session, instant)}:
        raise refused(403, "department_refused", "Vous ne demandez que pour votre pôle.")
    found = room(db, department_id, first_day(month), instant, current_settings(request, db))
    if found.budget_xaf is None:
        return RoomOut(budget_xaf=None, left_xaf=None)
    return RoomOut(budget_xaf=found.budget_xaf, left_xaf=found.budget_xaf - found.counted_xaf)


# --- Demander ---


def _check_links(db: Session, session: CurrentSession, body: RequestIn, at: datetime) -> None:
    """Chaque identifiant reçu désigne quelque chose que cette personne peut choisir."""
    if db.get(ExpenseCategory, body.category_id) is None:
        raise refused(422, "category_not_found", "Catégorie introuvable.")
    if body.beneficiary_id == session.user_id:
        raise refused(422, "beneficiary_self", "Pour vous-même, laissez le bénéficiaire vide.")
    for person_id in (body.beneficiary_id, body.conflict_id):
        if person_id is not None:
            person = db.get(User, person_id)
            if person is None or person.status != "active":
                raise refused(422, "person_not_found", "Personne introuvable.")
    if body.payee_id is not None:
        payee = payees(db, [body.payee_id]).get(body.payee_id)
        if payee is None or payee.archived:
            raise refused(422, "payee_not_found", "Bénéficiaire introuvable.")
    if body.objective_id is not None and body.objective_id not in {
        o.id for o in _objectives(db, session, at)
    }:
        raise refused(422, "objective_not_found", "Objectif introuvable.")
    if body.program_id is not None:
        program = next((p for p in _programs(db, session, at) if p.id == body.program_id), None)
        if program is None or (
            body.phase_id is not None and body.phase_id not in {p.id for p in program.phases}
        ):
            raise refused(422, "program_not_found", "Programme introuvable.")


def _plan(
    body: RequestIn, total_xaf: Decimal, deposit_max_percent: int, today: date
) -> list[tuple[date, Decimal, Decimal]]:
    """Échéancier : (date, montant d'origine, XAF) ; le dernier versement prend l'arrondi."""
    if not body.installments:
        return []
    unit = Decimal("0.01") if body.currency == "EUR" else Decimal(1)
    originals = [
        i.amount
        if i.amount is not None
        else (body.amount * (i.percent or 0) / 100).quantize(unit, ROUND_DOWN)
        for i in body.installments
    ]
    percents = [i.percent for i in body.installments]
    if None not in percents and sum(p or 0 for p in percents) == 100:
        originals[-1] = body.amount - sum(originals[:-1], ZERO)
    reason = policy.check_installments(
        [(i.due_on, amount) for i, amount in zip(body.installments, originals, strict=True)],
        body.amount,
        deposit_max_percent,
        today,
    )
    if reason:
        raise refused(422, "installments_refused", reason + ".")
    amounts = [to_xaf(amount, Currency(body.currency)) for amount in originals]
    amounts[-1] = total_xaf - sum(amounts[:-1], ZERO)
    return [
        (i.due_on, original, amount)
        for i, original, amount in zip(body.installments, originals, amounts, strict=True)
    ]


def _add_files(
    db: Session, user_id: uuid.UUID, request_id: uuid.UUID, file_ids: list[uuid.UUID], kind: str
) -> list[uuid.UUID]:
    files = own_files(db, user_id, file_ids)
    if files is None:
        raise refused(422, *MISSING_FILE)
    known = set(
        db.scalars(
            select(ExpenseRequestFile.file_id).where(ExpenseRequestFile.request_id == request_id)
        )
    )
    for file_id in files:
        if file_id not in known:
            db.add(ExpenseRequestFile(request_id=request_id, file_id=file_id, kind=kind))
    return files


def _record(
    request: Request,
    db: Session,
    session: CurrentSession,
    row: ExpenseRequest,
    action: str,
    at: datetime,
    after: dict[str, object],
    reason: str | None = None,
) -> None:
    record_event(
        db,
        category=Category.BUSINESS,
        action=f"expense_request.{action}",
        actor_id=session.user_id,
        resource_type="expense_request",
        resource_id=row.id,
        occurred_at=at,
        after=after,
        rationale=reason,
        context=context_of(request),
        chain=CHAIN,
    )


def _notify_expected(
    request: Request, db: Session, rows: list[ExpenseRequest], at: datetime
) -> None:
    """Le valideur attendu, ou l'alerte si personne ne peut valider."""
    sender = request.app.state.mail_sender
    told: dict[NotificationTitle, set[uuid.UUID]] = {}
    for state in states(db, rows, at, current_settings(request, db)).values():
        if state.row.id not in {r.id for r in rows}:
            continue
        waiting = expense_policy.expected(state.decision, state.circuit, state.limit)
        if waiting:
            told.setdefault(NotificationTitle.EXPENSE_REQUEST_TO_VALIDATE, set()).update(waiting)
        elif waiting is not None:
            logger.warning("Demande de dépense bloquée : aucun valideur éligible")
            told.setdefault(NotificationTitle.EXPENSE_REQUEST_BLOCKED, set()).update(
                state.circuit.presidents | state.circuit.finance
            )
    for title, people in told.items():
        notify(db, sender, people, title, path=PATH)


@router.post("/expense-requests", response_model=RequestView, status_code=201)
def submit(
    request: Request,
    body: RequestIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUBMIT, csrf=True)],
    db: DB,
) -> RequestView:
    """Une demande, ou deux liées quand un autre pôle en paie une part."""
    instant = now(request)
    today = local_day(instant)
    settings = current_settings(request, db)
    if body.department_id not in {d.id for d in submit_departments(db, session, instant)}:
        raise refused(403, "department_refused", "Vous ne demandez que pour votre pôle.")
    if body.wanted_on < today:
        raise refused(422, "wanted_in_past", "La date souhaitée est passée.")
    _check_links(db, session, body, instant)
    currency = Currency(body.currency)
    total = to_xaf(body.amount, currency)
    parts = [(body.department_id, body.amount, total)]
    if body.share is not None:
        other = db.get(Department, body.share.department_id)
        if other is None or not other.active:
            raise refused(422, "department_not_found", "Pôle introuvable.")
        shared = to_xaf(body.share.amount, currency)
        parts = [
            (body.department_id, body.amount - body.share.amount, total - shared),
            (other.id, body.share.amount, shared),
        ]
    plan = _plan(body, total, settings.expense_request_deposit_max_percent, today)
    rows: list[ExpenseRequest] = []
    # Toujours dans le même ordre : deux partages croisés ne se bloquent pas l'un l'autre.
    beyond = {
        department_id: over_budget(
            db,
            department_id,
            [(due, xaf) for due, _, xaf in plan] or [(body.wanted_on, amount)],
            instant,
            settings,
        )
        for department_id, _, amount in sorted(parts, key=lambda p: str(p[0]))
    }
    for department_id, original, amount in parts:
        row = ExpenseRequest(
            department_id=department_id,
            category_id=body.category_id,
            description=body.description,
            rationale=body.rationale,
            amount_original=original,
            currency=body.currency,
            amount_xaf=amount,
            circuit_amount_xaf=total,
            wanted_on=body.wanted_on,
            funding=body.funding,
            beneficiary_id=body.beneficiary_id,
            payee_id=body.payee_id,
            conflict_id=body.conflict_id,
            conflict_reason=body.conflict_reason,
            objective_id=body.objective_id,
            program_id=body.program_id,
            phase_id=body.phase_id,
            periodicity=body.periodicity,
            durable=body.durable,
            linked_to_id=rows[0].id if rows else None,
            over_budget=beyond[department_id],
            author_id=session.user_id,
            submitted_at=instant,
        )
        db.add(row)
        db.flush()
        rows.append(row)
        files = _add_files(db, session.user_id, row.id, body.file_ids, "quote")
        for position, (due_on, part, xaf) in enumerate(plan, start=1):
            db.add(
                ExpenseRequestInstallment(
                    request_id=row.id,
                    position=position,
                    due_on=due_on,
                    amount_original=part,
                    amount_xaf=xaf,
                )
            )
        _record(
            request,
            db,
            session,
            row,
            "submitted",
            instant,
            {
                "department_id": department_id,
                "files": len(files),
                "over_budget": row.over_budget,
                "conflict_id": row.conflict_id,
            },
        )
    db.commit()
    _notify_expected(request, db, rows, instant)
    return RequestView(requests=_out(request, db, session, rows, instant))


@router.post("/expense-requests/{request_id}/surplus", response_model=RequestOut, status_code=201)
def ask_more(
    request: Request,
    request_id: uuid.UUID,
    body: SurplusIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUBMIT, csrf=True)],
    db: DB,
) -> RequestOut:
    """Le prix réel dépasse la marge : le supplément repasse par le circuit, au montant total."""
    instant = now(request)
    parent = _found(db, session, request_id, instant)
    lock(db, parent.id)
    settings = current_settings(request, db)
    state = state_of(db, parent, instant, settings)
    if (
        parent.author_id != session.user_id
        or parent.surplus_of_id is not None
        or policy.status(state.policy, local_day(instant)) not in policy.OPEN
        or state.policy.surplus_waiting
    ):
        raise refused(
            409, "surplus_refused", "Un surplus se demande sur sa demande en cours, un à la fois."
        )
    amount = to_xaf(body.amount, Currency(parent.currency))
    today = local_day(instant)
    row = ExpenseRequest(
        department_id=parent.department_id,
        category_id=parent.category_id,
        description=parent.description,
        rationale=body.rationale,
        amount_original=body.amount,
        currency=parent.currency,
        amount_xaf=amount,
        circuit_amount_xaf=parent.circuit_amount_xaf
        + state.policy.granted_xaf
        - parent.amount_xaf
        + amount,
        wanted_on=max(parent.wanted_on, today),
        funding=parent.funding,
        beneficiary_id=parent.beneficiary_id,
        payee_id=parent.payee_id,
        conflict_id=parent.conflict_id,
        conflict_reason=parent.conflict_reason,
        objective_id=parent.objective_id,
        program_id=parent.program_id,
        phase_id=parent.phase_id,
        durable=parent.durable,
        surplus_of_id=parent.id,
        over_budget=over_budget(
            db,
            parent.department_id,
            [(max(parent.wanted_on, today), amount)],
            instant,
            settings,
        ),
        author_id=session.user_id,
        submitted_at=instant,
    )
    db.add(row)
    db.flush()
    _record(
        request,
        db,
        session,
        row,
        "surplus_asked",
        instant,
        {"surplus_of_id": parent.id, "over_budget": row.over_budget},
        body.rationale,
    )
    db.commit()
    _notify_expected(request, db, [row], instant)
    return _one(request, db, session, parent, instant)


def _one(
    request: Request, db: Session, session: CurrentSession, row: ExpenseRequest, at: datetime
) -> RequestOut:
    return _out(request, db, session, [row], at)[0]


# --- Accorder, refuser, annuler, prolonger ---


def _locked(
    request: Request, db: Session, session: CurrentSession, request_id: uuid.UUID, at: datetime
) -> State:
    """L'état de la demande sous son verrou, pour qui la voit."""
    row = _found(db, session, request_id, at)
    # Un surplus change ce que vaut sa demande : un seul verrou pour les deux.
    lock(db, row.surplus_of_id or row.id)
    return state_of(db, row, at, current_settings(request, db))


def _add_event(
    request: Request,
    db: Session,
    session: CurrentSession,
    state: State,
    kind: str,
    at: datetime,
    reason: str | None = None,
    **values: date | Decimal | uuid.UUID | None,
) -> None:
    event = ExpenseRequestEvent(
        request_id=state.row.id,
        kind=kind,
        actor_id=session.user_id,
        reason=reason,
        occurred_at=at,
        **values,
    )
    db.add(event)
    db.flush()
    state.events.append(event)
    _record(request, db, session, state.row, kind, at, {"event_id": event.id}, reason)


def _start_commitment(db: Session, state: State, actor: uuid.UUID, at: datetime) -> uuid.UUID:
    """Abonnement accordé : ses échéances suivent ensuite la règle des engagements (§6.D)."""
    row = state.row
    commitment = Commitment(
        name=row.description[:120],
        kind="other",
        referent_id=row.author_id,
        department_id=row.department_id,
        category_id=row.category_id,
        rationale=row.rationale,
        periodicity=row.periodicity,
        first_due_on=row.wanted_on,
        auto_renew=True,
        termination_deadline=None,
        reminder_days=30,
        created_by=actor,
        created_at=at,
    )
    db.add(commitment)
    db.flush()
    db.add(
        CommitmentAmount(
            commitment_id=commitment.id,
            amount_original=row.amount_original,
            currency=row.currency,
            amount_xaf=row.amount_xaf,
            valid_from=row.wanted_on,
            rationale=row.rationale,
            recorded_by=actor,
            recorded_at=at,
        )
    )
    record_event(
        db,
        category=Category.BUSINESS,
        action="commitment.created",
        actor_id=actor,
        resource_type="commitment",
        resource_id=commitment.id,
        occurred_at=at,
        after={"expense_request_id": row.id},
        chain=CHAIN,
    )
    return commitment.id


@router.post("/expense-requests/{request_id}/approve", response_model=RequestOut)
def approve(
    request: Request,
    request_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_VALIDATE, csrf=True)],
    db: DB,
) -> RequestOut:
    instant = now(request)
    state = _locked(request, db, session, request_id, instant)
    row = state.row
    decision = _may_decide(session.user_id, state)
    if not decision.allowed:
        raise refused(403, "expense_request_approve_refused", decision.reason or "Refusé.")
    # Cette validation est-elle la dernière ? L'accord fixe alors la date d'expiration.
    after = expense_policy.status(
        replace(state.decision, approvals=(*state.decision.approvals, session.user_id)),
        state.circuit,
        state.limit,
    )
    granted = after is expense_policy.ExpenseStatus.APPROVED
    settings = current_settings(request, db)
    until = None
    if granted and row.surplus_of_id is None and row.periodicity is None:
        # Jamais avant la date souhaitée : une demande pour dans six mois ne meurt pas en route.
        start = max(local_day(instant), row.wanted_on)
        until = policy.until(start, settings.expense_request_expiry_days)
    commitment_id = (
        _start_commitment(db, state, session.user_id, instant)
        if granted and row.periodicity
        else None
    )
    _add_event(
        request, db, session, state, "approved", instant, until=until, commitment_id=commitment_id
    )
    if commitment_id is not None:
        _add_event(request, db, session, state, "closed", instant)
    db.commit()
    if not granted:
        _notify_expected(request, db, [row], instant)
        return _one(request, db, session, row, instant)
    sender = request.app.state.mail_sender
    notify(db, sender, {row.author_id}, NotificationTitle.EXPENSE_REQUEST_APPROVED, path=PATH)
    if row.funding == policy.Funding.ADVANCE and row.surplus_of_id is None:
        if state.payers:
            notify(db, sender, state.payers, NotificationTitle.EXPENSE_ADVANCE_TO_PAY, path=PATH)
        else:
            logger.warning("Avance bloquée : aucun membre de la finance éligible")
            notify(
                db,
                sender,
                state.circuit.presidents | state.circuit.finance,
                NotificationTitle.EXPENSE_PAYMENT_BLOCKED,
                path=PATH,
            )
    return _one(request, db, session, row, instant)


@router.post("/expense-requests/{request_id}/reject", response_model=RequestOut)
def reject(
    request: Request,
    request_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_VALIDATE, csrf=True)],
    db: DB,
) -> RequestOut:
    """Refus motivé (RG-11). Pas d'accord à un autre montant : le motif le dit, on redemande."""
    instant = now(request)
    state = _locked(request, db, session, request_id, instant)
    decision = _may_decide(session.user_id, state)
    if not decision.allowed:
        raise refused(403, "expense_request_reject_refused", decision.reason or "Refusé.")
    _add_event(request, db, session, state, "rejected", instant, body.reason)
    db.commit()
    notify(
        db,
        request.app.state.mail_sender,
        {state.row.author_id},
        NotificationTitle.EXPENSE_REQUEST_REJECTED,
        path=PATH,
    )
    return _one(request, db, session, state.row, instant)


def _lock_expense(db: Session, expense_id: uuid.UUID) -> None:
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.expense.{expense_id}"},
    )


@router.post("/expense-requests/{request_id}/withdraw", response_model=RequestOut)
def withdraw(
    request: Request,
    request_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUBMIT, csrf=True)],
    db: DB,
) -> RequestOut:
    """Le demandeur annule tant que rien n'est payé ; ses versements en attente s'arrêtent avec."""
    instant = now(request)
    state = _locked(request, db, session, request_id, instant)
    decision = _may_withdraw(session.user_id, state, local_day(instant))
    if not decision.allowed:
        raise refused(403, "expense_request_withdraw_refused", decision.reason or "Refusé.")
    targets = [state, *state.surpluses]
    for target in targets:
        if target.last("rejected", "cancelled") is None:
            _add_event(request, db, session, target, "cancelled", instant, body.reason)
    for item in state.linked:
        if item.settled is not None:
            continue
        _lock_expense(db, item.row.id)
        db.add(
            ExpenseEvent(
                expense_id=item.row.id,
                kind="cancelled",
                actor_id=session.user_id,
                reason=body.reason,
                occurred_at=instant,
            )
        )
        record_event(
            db,
            category=Category.BUSINESS,
            action="expense.withdrawn",
            actor_id=session.user_id,
            resource_type="expense",
            resource_id=item.row.id,
            occurred_at=instant,
            after={"request_id": state.row.id},
            rationale=body.reason,
            context=context_of(request),
            chain=CHAIN,
        )
    db.commit()
    return _one(request, db, session, state.row, instant)


@router.post("/expense-requests/{request_id}/extend", response_model=RequestOut)
def extend(
    request: Request,
    request_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_VALIDATE, csrf=True)],
    db: DB,
) -> RequestOut:
    """Redonner le délai entier à une demande qui expire, ou qui vient d'expirer."""
    instant = now(request)
    today = local_day(instant)
    state = _locked(request, db, session, request_id, instant)
    decision = policy.may_extend(session.user_id, state.extenders, state.policy, today)
    if state.row.surplus_of_id is not None or not decision.allowed:
        raise refused(403, "expense_request_extend_refused", decision.reason or "Refusé.")
    days = current_settings(request, db).expense_request_expiry_days
    _add_event(
        request,
        db,
        session,
        state,
        "extended",
        instant,
        body.reason,
        until=policy.until(today, days),
    )
    db.commit()
    return _one(request, db, session, state.row, instant)


# --- Verser, justifier, rendre, clôturer ---


@router.post("/expense-requests/{request_id}/expenses", response_model=RequestOut, status_code=201)
def add_payment(
    request: Request,
    request_id: uuid.UUID,
    body: PaymentIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUBMIT, csrf=True)],
    db: DB,
) -> RequestOut:
    """Facture reçue ou achat à rembourser : une dépense liée, à payer, déjà accordée."""
    if body.pay is not None:
        raise refused(403, "expense_paid_refused", "Paiement réservé à la finance.")
    return _pay_part(request, db, session, request_id, body)


@router.post("/expense-requests/{request_id}/pay", response_model=RequestOut, status_code=201)
def pay_part(
    request: Request,
    request_id: uuid.UUID,
    body: PaymentIn,
    session: Annotated[
        CurrentSession, requires(Permission.EXPENSES_PAY, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> RequestOut:
    """La finance verse dans le même geste : avance, acompte, solde ou achat à la carte."""
    if body.pay is None:
        raise refused(422, "paid_on_required", "Date de paiement attendue.")
    return _pay_part(request, db, session, request_id, body)


def _pay_part(
    request: Request, db: Session, session: CurrentSession, request_id: uuid.UUID, body: PaymentIn
) -> RequestOut:
    instant = now(request)
    today = local_day(instant)
    settings = current_settings(request, db)
    state = _locked(request, db, session, request_id, instant)
    row, me = state.row, session.user_id
    advance = row.funding == policy.Funding.ADVANCE
    if row.surplus_of_id is not None:
        raise refused(409, "expense_request_pay_refused", "Payez la demande, pas son surplus.")
    pays = me in state.payers
    if body.pay is not None and not pays:
        raise refused(
            403, "expense_paid_refused", "Paiement par la finance, jamais à la personne concernée."
        )
    if body.pay is None and (advance or not (pays or me in (row.author_id, row.beneficiary_id))):
        raise refused(403, "expense_request_pay_refused", "Versement enregistré par la finance.")
    if body.spent_on > today or (body.pay is not None and body.pay.paid_on > today):
        raise refused(422, "expense_in_future", "Une dépense ne peut pas être datée du futur.")
    amount = to_xaf(body.amount, Currency(row.currency))
    decision = policy.may_add(
        state.policy, amount, settings.expense_request_margin_percent, body.rationale, today
    )
    if not decision.allowed:
        raise refused(409, "expense_request_pay_refused", decision.reason or "Refusé.")
    files = own_files(db, me, body.file_ids)
    if files is None:
        raise refused(422, *MISSING_FILE)
    if advance and state.policy.justified_xaf is not None:
        # Complément : l'achat est déjà justifié, ses pièces suivent le versement.
        files += [
            f
            for f in db.scalars(
                select(ExpenseRequestFile.file_id).where(
                    ExpenseRequestFile.request_id == row.id, ExpenseRequestFile.kind == "receipt"
                )
            )
            if f not in files
        ]
    expense = Expense(
        department_id=row.department_id,
        category_id=row.category_id,
        amount_original=body.amount,
        currency=row.currency,
        amount_xaf=amount,
        spent_on=body.spent_on,
        description=row.description,
        rationale=body.rationale or row.rationale,
        paid_by="company" if row.funding == policy.Funding.COMPANY else "employee",
        author_id=row.author_id,
        submitted_at=instant,
        request_id=row.id,
        beneficiary_id=row.beneficiary_id,
        conflict_id=row.conflict_id,
        purchase_on=row.wanted_on if advance else None,
    )
    db.add(expense)
    db.flush()
    for file_id in files:
        db.add(ExpenseFile(expense_id=expense.id, file_id=file_id))
    db.flush()
    _audit_expense(request, db, session, expense, "submitted", instant)
    if body.pay is not None:
        refuse_payment(request, db, expense)
        db.add(
            ExpensePayment(
                expense_id=expense.id,
                kind="paid",
                paid_on=body.pay.paid_on,
                reference=body.pay.reference,
                means=body.pay.means,
                actor_id=me,
                occurred_at=instant,
            )
        )
        _audit_expense(request, db, session, expense, "paid", instant)
    db.commit()
    if body.pay is None:
        payers = state.payers
        notify(
            db,
            request.app.state.mail_sender,
            payers or state.circuit.presidents | state.circuit.finance,
            NotificationTitle.EXPENSE_TO_PAY
            if payers
            else NotificationTitle.EXPENSE_PAYMENT_BLOCKED,
        )
    return _one(request, db, session, row, instant)


def _audit_expense(
    request: Request, db: Session, session: CurrentSession, row: Expense, step: str, at: datetime
) -> None:
    record_event(
        db,
        category=Category.BUSINESS,
        action=f"expense.{step}",
        actor_id=session.user_id,
        resource_type="expense",
        resource_id=row.id,
        occurred_at=at,
        after={"request_id": row.request_id},
        context=context_of(request),
        chain=CHAIN,
    )


@router.post("/expense-requests/{request_id}/justify", response_model=RequestOut)
def justify(
    request: Request,
    request_id: uuid.UUID,
    body: JustifyIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUBMIT, csrf=True)],
    db: DB,
) -> RequestOut:
    """Après l'achat, l'employé dit ce qu'il a dépensé de son avance, reçus à l'appui."""
    instant = now(request)
    state = _locked(request, db, session, request_id, instant)
    row = state.row
    if session.user_id not in (row.author_id, row.beneficiary_id):
        raise refused(403, "justify_refused", "Seule la personne qui a l'avance la justifie.")
    today = local_day(instant)
    decision = policy.may_justify(state.policy, today)
    if not decision.allowed:
        raise refused(409, "justify_refused", decision.reason or "Refusé.")
    if body.purchased_on > today:
        raise refused(422, "expense_in_future", "Une dépense ne peut pas être datée du futur.")
    if body.spent_xaf > 0 and not body.file_ids and state.receipts == 0:
        raise refused(422, "receipt_required", "Joignez au moins un reçu.")
    files = _add_files(db, session.user_id, row.id, body.file_ids, "receipt")
    for item in state.linked:
        if item.settled == "cancelled":
            continue
        known = set(
            db.scalars(select(ExpenseFile.file_id).where(ExpenseFile.expense_id == item.row.id))
        )
        for file_id in files:
            if file_id not in known:
                db.add(ExpenseFile(expense_id=item.row.id, file_id=file_id))
    _add_event(
        request,
        db,
        session,
        state,
        "justified",
        instant,
        spent_xaf=body.spent_xaf,
        purchased_on=body.purchased_on,
    )
    db.commit()
    notify(
        db,
        request.app.state.mail_sender,
        state.payers,
        NotificationTitle.EXPENSE_ADVANCE_TO_CLOSE,
        path=PATH,
    )
    return _one(request, db, session, row, instant)


@router.post("/expense-requests/{request_id}/return", response_model=RequestOut)
def record_return(
    request: Request,
    request_id: uuid.UUID,
    body: ReturnIn,
    session: Annotated[
        CurrentSession, requires(Permission.EXPENSES_PAY, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> RequestOut:
    """Le reste de l'avance est revenu : une écriture liée baisse la dépense d'autant."""
    instant = now(request)
    state = _locked(request, db, session, request_id, instant)
    decision = policy.may_return(session.user_id, state.payers, state.policy)
    if not decision.allowed:
        raise refused(403, "return_refused", decision.reason or "Refusé.")
    if body.returned_on > local_day(instant):
        raise refused(422, "expense_paid_on_future", "Date de retour dans le futur.")
    left = state.policy.to_return_xaf
    for item in reversed(state.linked):
        part = min(left, item.amount_xaf) if item.settled == "paid" else ZERO
        if part <= 0:
            continue
        _lock_expense(db, item.row.id)
        entry = ExpenseCorrection(
            expense_id=item.row.id,
            difference_xaf=-part,
            rationale="Reste de l'avance de frais, rendu",
            proposed_by=session.user_id,
            proposed_at=instant,
            returned_on=body.returned_on,
            reference=body.reference,
        )
        db.add(entry)
        db.flush()
        record_event(
            db,
            category=Category.BUSINESS,
            action="expense.advance_returned",
            actor_id=session.user_id,
            resource_type="expense",
            resource_id=item.row.id,
            occurred_at=instant,
            after={"correction_id": entry.id, "request_id": state.row.id},
            context=context_of(request),
            chain=CHAIN,
        )
        left -= part
    db.commit()
    return _one(request, db, session, state.row, instant)


@router.post("/expense-requests/{request_id}/close", response_model=RequestOut)
def close(
    request: Request,
    request_id: uuid.UUID,
    body: CloseIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_PAY, csrf=True)],
    db: DB,
) -> RequestOut:
    """Tout est payé et justifié : ce qui reste engagé est libéré."""
    instant = now(request)
    state = _locked(request, db, session, request_id, instant)
    decision = policy.may_close(
        session.user_id, state.payers, state.policy, body.reason, local_day(instant)
    )
    if state.row.surplus_of_id is not None or not decision.allowed:
        raise refused(409, "expense_request_close_refused", decision.reason or "Refusé.")
    _add_event(request, db, session, state, "closed", instant, body.reason)
    db.commit()
    return _one(request, db, session, state.row, instant)


# --- Devis et justificatifs ---


@router.get("/expense-requests/{request_id}/files", response_model=FileList)
def request_files(
    request: Request,
    request_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_READ)],
    db: DB,
) -> FileList:
    """Devis et reçus de la demande, et pièces de ses versements, pour qui voit la demande."""
    row = _found(db, session, request_id, now(request))
    return attached(db, _file_ids(row.id))


def _file_ids(request_id: uuid.UUID) -> Select[uuid.UUID]:
    linked = (
        select(ExpenseFile.file_id)
        .join(Expense, Expense.id == ExpenseFile.expense_id)
        .where(Expense.request_id == request_id)
    )
    own = select(ExpenseRequestFile.file_id).where(ExpenseRequestFile.request_id == request_id)
    return select(StoredFile.id).where(StoredFile.id.in_(own) | StoredFile.id.in_(linked))


@router.post("/expense-requests/{request_id}/files/{file_id}/link", response_model=LinkOut)
def request_file_link(
    request: Request,
    request_id: uuid.UUID,
    file_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_READ, csrf=True)],
    db: DB,
) -> LinkOut:
    row = _found(db, session, request_id, now(request))
    if file_id not in set(db.scalars(_file_ids(row.id))):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return issue_link(request, db, session.user_id, file_id, "/api/expense-requests/files/download")


@router.get("/expense-requests/files/download/{token}", response_class=VerifiedFileResponse)
def request_file_download(
    request: Request,
    token: str,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_READ)],
    db: DB,
) -> VerifiedFileResponse:
    """Le périmètre est revérifié ici, comme pour une dépense."""
    link = take_link(request, db, session.user_id, token)
    stored = db.get(StoredFile, link.file_id)
    owners = set(
        db.scalars(
            select(ExpenseRequestFile.request_id).where(ExpenseRequestFile.file_id == link.file_id)
        )
    ) | set(
        db.scalars(
            select(Expense.request_id)
            .join(ExpenseFile, ExpenseFile.expense_id == Expense.id)
            .where(ExpenseFile.file_id == link.file_id, Expense.request_id.is_not(None))
        )
    )
    if stored is None or not any(
        find_visible(db, session, owner, now(request)) is not None for owner in owners if owner
    ):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return serve(request, db, session.user_id, link, stored)
