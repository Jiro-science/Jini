"""Engagements récurrents (SPEC §6.D) : liste, création, montants datés, statut, renouvellement.

- La finance et le Président créent et gèrent (choix prudent, journal #83) ; les fondateurs
  voient tout ; un référent voit les siens et répond à « Toujours utile ? ».
- Rien ne se modifie : un nouveau montant s'ajoute avec sa date d'effet (RG-15) ; suspension,
  reprise et arrêt sont des événements avec leur pourquoi ; un arrêt est définitif.
- Un montant corrigé après coup ne change aucune dépense : celles qui portent l'ancien montant sont
  signalées à la finance (#213), qui les refuse, les annule ou les corrige (circuit habituel).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.capital.amounts import Currency, to_xaf
from jini.capital.notify import notify
from jini.capital.service import holders
from jini.commitments.models import Commitment, CommitmentAmount, CommitmentEvent
from jini.commitments.service import State, outdated_expenses, states
from jini.dates import EntryDate, local_day
from jini.db.session import db_session
from jini.entries import EntryModel
from jini.expenses.models import ExpenseCategory
from jini.expenses.service import CHAIN
from jini.identity.models import User
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.mail import JiniPath, NotificationTitle
from jini.organisation.models import Department, PersonProfile
from jini.policies import commitments as policy

router = APIRouter(tags=["commitments"])
DB = Annotated[Session, Depends(db_session, scope="function")]
Kind = Literal[
    "rent",
    "insurance",
    "telecom",
    "software",
    "hosting",
    "domain",
    "service_contract",
    "equipment_rental",
    "membership",
    "other",
]
# Mêmes valeurs que `KINDS` (contrainte de la base) : vérifié par test_commitments.py.

NOT_FOUND = {"code": "commitment_not_found", "message": "Engagement introuvable."}


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _why(value: str) -> str:
    value = " ".join(value.split())
    if len(value) < 3:
        raise ValueError("pourquoi trop court")
    return value


class AmountIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    currency: Literal["XAF", "EUR"] = "XAF"
    valid_from: EntryDate
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _why(value)


class CommitmentIn(EntryModel):
    name: str = Field(min_length=3, max_length=120)
    kind: Kind
    referent_id: uuid.UUID
    department_id: uuid.UUID
    category_id: uuid.UUID
    rationale: str = Field(max_length=500)
    periodicity: Literal["monthly", "quarterly", "yearly"]
    first_due_on: EntryDate
    auto_renew: bool = True
    termination_deadline: EntryDate | None = None
    reminder_days: int = Field(default=30, ge=1, le=365)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    currency: Literal["XAF", "EUR"] = "XAF"

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _why(value)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return " ".join(value.split())

    @model_validator(mode="after")
    def _dates(self) -> "CommitmentIn":
        if self.termination_deadline and self.termination_deadline < self.first_due_on:
            raise ValueError("date limite de résiliation avant la première échéance")
        return self


class StatusIn(BaseModel):
    action: Literal["suspend", "resume", "stop"]
    reason: str = Field(max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str) -> str:
        return _why(value)


class RenewalIn(BaseModel):
    answer: Literal["yes", "no"]
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _reason(self) -> "RenewalIn":
        if self.answer == "no":
            self.reason = _why(self.reason or "")
        return self


class AmountOut(BaseModel):
    """Historique : un montant remplacé reste, avec son pourquoi."""

    valid_from: date
    amount_xaf: Decimal
    rationale: str
    recorded_at: datetime
    # Un autre montant a été enregistré ensuite pour la même date de début.
    replaced: bool


class OutdatedOut(BaseModel):
    due_on: date
    amount_xaf: Decimal
    expected_xaf: Decimal
    paid: bool
    correcting: bool


class CommitmentOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    referent: str
    mine: bool
    department: str
    category: str
    rationale: str
    periodicity: str
    first_due_on: date
    auto_renew: bool
    termination_deadline: date | None
    reminder_days: int
    status: str
    current_amount_xaf: Decimal | None
    next_due_on: date | None
    # Montant prévu à la prochaine échéance (avant la première, il n'y a pas de montant en cours).
    next_amount_xaf: Decimal | None
    amounts: list[AmountOut]
    # Dépenses créées avec un ancien montant : pour qui gère les engagements seulement.
    outdated_expenses: list[OutdatedOut]
    # « Toujours utile ? » à poser au référent : la date limite concernée.
    renewal_deadline: date | None
    can_answer: bool


class Choice(BaseModel):
    id: uuid.UUID
    name: str


class CommitmentView(BaseModel):
    commitments: list[CommitmentOut]
    can_manage: bool
    departments: list[Choice]
    categories: list[Choice]
    people: list[Choice]


def _permissions(db: Session, session: CurrentSession, at: datetime) -> frozenset[Permission]:
    return effective_permissions(
        roles_of(db, session.user_id, at), session.amr, session.passkey_count
    )


def _names(db: Session) -> dict[uuid.UUID, str]:
    return {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
        )
    }


def _out(
    db: Session,
    items: list[State],
    viewer: uuid.UUID,
    rights: frozenset[Permission],
    at: datetime,
) -> list[CommitmentOut]:
    names = _names(db)
    departments = {d.id: d.name for d in db.scalars(select(Department))}
    categories = {c.id: c.name for c in db.scalars(select(ExpenseCategory))}
    today = local_day(at)
    manages = Permission.COMMITMENTS_MANAGE in rights
    outdated = outdated_expenses(db, items) if manages else {}
    result = []
    for state in items:
        c = state.commitment
        deadline = state.pending_deadline(today)
        next_due = state.next_due(today)
        following = [*state.amounts[1:], None]
        result.append(
            CommitmentOut(
                id=c.id,
                name=c.name,
                kind=c.kind,
                referent=names.get(c.referent_id, ""),
                mine=c.referent_id == viewer,
                department=departments.get(c.department_id, ""),
                category=categories.get(c.category_id, ""),
                rationale=c.rationale,
                periodicity=c.periodicity,
                first_due_on=c.first_due_on,
                auto_renew=c.auto_renew,
                termination_deadline=c.termination_deadline,
                reminder_days=c.reminder_days,
                status=state.status.value,
                current_amount_xaf=state.amount_at(today),
                next_due_on=next_due,
                next_amount_xaf=state.amount_at(next_due) if next_due else None,
                amounts=[
                    AmountOut(
                        valid_from=a.valid_from,
                        amount_xaf=a.amount_xaf,
                        rationale=a.rationale,
                        recorded_at=a.recorded_at,
                        replaced=later is not None and later.valid_from == a.valid_from,
                    )
                    for a, later in zip(state.amounts, following, strict=True)
                ],
                outdated_expenses=[
                    OutdatedOut(
                        due_on=o.due_on,
                        amount_xaf=o.amount_xaf,
                        expected_xaf=o.expected_xaf,
                        paid=o.paid,
                        correcting=o.correcting,
                    )
                    for o in outdated.get(c.id, [])
                ],
                renewal_deadline=deadline,
                can_answer=deadline is not None and c.referent_id == viewer,
            )
        )
    return result


def _view(
    db: Session, session: CurrentSession, commitment_id: uuid.UUID, at: datetime
) -> CommitmentOut:
    rights = _permissions(db, session, at)
    return _out(db, states(db, [commitment_id]), session.user_id, rights, at)[0]


@router.get("/commitments", response_model=CommitmentView)
def list_commitments(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.COMMITMENTS_LIST)],
    db: DB,
) -> CommitmentView:
    instant = now(request)
    permissions = _permissions(db, session, instant)
    items = states(db)
    if Permission.COMMITMENTS_READ_ALL not in permissions:
        items = [s for s in items if s.commitment.referent_id == session.user_id]
    manage = Permission.COMMITMENTS_MANAGE in permissions
    names = _names(db) if manage else {}
    active = (
        {u for u in db.scalars(select(User.id).where(User.status == "active"))} if manage else set()
    )
    return CommitmentView(
        commitments=_out(db, items, session.user_id, permissions, instant),
        can_manage=manage,
        departments=[
            Choice(id=d.id, name=d.name)
            for d in db.scalars(
                select(Department).where(Department.active.is_(True)).order_by(Department.name)
            )
        ]
        if manage
        else [],
        categories=[
            Choice(id=c.id, name=c.name)
            for c in db.scalars(select(ExpenseCategory).order_by(ExpenseCategory.name))
        ]
        if manage
        else [],
        people=sorted(
            (Choice(id=uid, name=name) for uid, name in names.items() if uid in active),
            key=lambda c: c.name,
        ),
    )


def _lock(db: Session, commitment_id: uuid.UUID) -> State:
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.commitment.{commitment_id}"},
    )
    found = states(db, [commitment_id])
    if not found:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return found[0]


@router.post("/commitments", response_model=CommitmentOut, status_code=201)
def create(
    request: Request,
    body: CommitmentIn,
    session: Annotated[CurrentSession, requires(Permission.COMMITMENTS_MANAGE, csrf=True)],
    db: DB,
) -> CommitmentOut:
    instant = now(request)
    referent = db.get(User, body.referent_id)
    if referent is None or referent.status != "active":
        raise _refused(422, "referent_not_found", "Référent introuvable.")
    department = db.get(Department, body.department_id)
    if department is None or not department.active:
        raise _refused(422, "department_not_found", "Pôle introuvable.")
    if db.get(ExpenseCategory, body.category_id) is None:
        raise _refused(422, "category_not_found", "Catégorie introuvable.")
    row = Commitment(
        name=body.name,
        kind=body.kind,
        referent_id=body.referent_id,
        department_id=body.department_id,
        category_id=body.category_id,
        rationale=body.rationale,
        periodicity=body.periodicity,
        first_due_on=body.first_due_on,
        auto_renew=body.auto_renew,
        termination_deadline=body.termination_deadline,
        reminder_days=body.reminder_days,
        created_by=session.user_id,
        created_at=instant,
    )
    db.add(row)
    db.flush()
    db.add(
        CommitmentAmount(
            commitment_id=row.id,
            amount_original=body.amount,
            currency=body.currency,
            amount_xaf=to_xaf(body.amount, Currency(body.currency)),
            valid_from=body.first_due_on,
            rationale=body.rationale,
            recorded_by=session.user_id,
            recorded_at=instant,
        )
    )
    record_event(
        db,
        category=Category.BUSINESS,
        action="commitment.created",
        actor_id=session.user_id,
        resource_type="commitment",
        resource_id=row.id,
        occurred_at=instant,
        after={"referent_id": row.referent_id, "department_id": row.department_id},
        rationale=body.rationale,
        chain=CHAIN,
    )
    db.commit()
    return _view(db, session, row.id, instant)


@router.post("/commitments/{commitment_id}/amounts", response_model=CommitmentOut)
def add_amount(
    request: Request,
    commitment_id: uuid.UUID,
    body: AmountIn,
    session: Annotated[CurrentSession, requires(Permission.COMMITMENTS_MANAGE, csrf=True)],
    db: DB,
) -> CommitmentOut:
    """Nouveau montant à partir d'une date (RG-15) ; à la même date de début, il remplace le
    précédent. Les dépenses déjà générées ne changent pas : la finance est prévenue."""
    state = _lock(db, commitment_id)
    instant = policy.recording_time(
        now(request), max((a.recorded_at for a in state.amounts), default=None)
    )
    if state.status is policy.CommitmentStatus.STOPPED:
        raise _refused(409, "commitment_stopped", "Engagement arrêté.")
    entry = CommitmentAmount(
        commitment_id=commitment_id,
        amount_original=body.amount,
        currency=body.currency,
        amount_xaf=to_xaf(body.amount, Currency(body.currency)),
        valid_from=body.valid_from,
        rationale=body.rationale,
        recorded_by=session.user_id,
        recorded_at=instant,
    )
    db.add(entry)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="commitment.amount_added",
        actor_id=session.user_id,
        resource_type="commitment",
        resource_id=commitment_id,
        occurred_at=instant,
        after={"amount_id": entry.id},
        rationale=body.rationale,
        chain=CHAIN,
    )
    db.commit()
    changed = states(db, [commitment_id])
    if outdated_expenses(db, changed):
        # Qui vient de saisir le voit à l'écran ; les autres reçoivent un lien, sans montant.
        role_holders = holders(db, instant)
        notify(
            db,
            request.app.state.mail_sender,
            (role_holders.finance or role_holders.presidents) - {session.user_id},
            NotificationTitle.COMMITMENT_EXPENSES_OUTDATED,
            path=JiniPath("/engagements"),
        )
    return _view(db, session, commitment_id, instant)


TRANSITIONS = {
    "suspend": ("suspended", {policy.CommitmentStatus.ACTIVE}),
    "resume": ("resumed", {policy.CommitmentStatus.SUSPENDED}),
    "stop": ("stopped", {policy.CommitmentStatus.ACTIVE, policy.CommitmentStatus.SUSPENDED}),
}


def _event(
    db: Session,
    session: CurrentSession,
    commitment_id: uuid.UUID,
    kind: str,
    reason: str | None,
    at: datetime,
    deadline: date | None = None,
) -> None:
    event = CommitmentEvent(
        commitment_id=commitment_id,
        kind=kind,
        deadline=deadline,
        reason=reason,
        actor_id=session.user_id,
        occurred_at=at,
    )
    db.add(event)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action=f"commitment.{kind}",
        actor_id=session.user_id,
        resource_type="commitment",
        resource_id=commitment_id,
        occurred_at=at,
        after={"event_id": event.id},
        rationale=reason,
        chain=CHAIN,
    )


@router.post("/commitments/{commitment_id}/status", response_model=CommitmentOut)
def change_status(
    request: Request,
    commitment_id: uuid.UUID,
    body: StatusIn,
    session: Annotated[CurrentSession, requires(Permission.COMMITMENTS_MANAGE, csrf=True)],
    db: DB,
) -> CommitmentOut:
    instant = now(request)
    state = _lock(db, commitment_id)
    kind, allowed = TRANSITIONS[body.action]
    if state.status not in allowed:
        raise _refused(
            409, "commitment_transition_refused", "Changement impossible depuis ce statut."
        )
    _event(db, session, commitment_id, kind, body.reason, instant)
    db.commit()
    return _view(db, session, commitment_id, instant)


@router.post("/commitments/{commitment_id}/renewal", response_model=CommitmentOut)
def answer_renewal(
    request: Request,
    commitment_id: uuid.UUID,
    body: RenewalIn,
    session: Annotated[CurrentSession, requires(Permission.COMMITMENTS_LIST, csrf=True)],
    db: DB,
) -> CommitmentOut:
    """« Toujours utile ? » : le référent seul répond ; non → arrêté avant la date limite."""
    instant = now(request)
    state = _lock(db, commitment_id)
    permissions = _permissions(db, session, instant)
    if state.commitment.referent_id != session.user_id:
        if Permission.COMMITMENTS_READ_ALL not in permissions:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        raise _refused(403, "renewal_referent_only", "Seul le référent répond.")
    deadline = state.pending_deadline(local_day(instant))
    if deadline is None:
        raise _refused(409, "renewal_not_due", "Aucune question de renouvellement en cours.")
    kind = "renewal_yes" if body.answer == "yes" else "renewal_no"
    _event(db, session, commitment_id, kind, body.reason, instant, deadline)
    db.commit()
    return _view(db, session, commitment_id, instant)
