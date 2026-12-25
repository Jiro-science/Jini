"""Bénéficiaires extérieurs (SPEC §6.C, RG-65, ADR-0066) : fournisseurs et prestataires.

- Créés par qui peut déclarer une dépense ; **vérifiés par la finance** avant le premier paiement.
- Contact et coordonnées bancaires : **la finance seule**, chaque lecture inscrite au journal et
  seulement quand elle sert (à vérifier, ou demande en cours).
- Changer les coordonnées demande une authentification récente, prévient la finance et le
  Président, et remet le bénéficiaire « à vérifier » (arnaque au faux RIB).
"""

import logging
import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.notify import notify
from jini.capital.service import holders
from jini.company_settings.service import current as current_settings
from jini.dates import local_day
from jini.db.session import db_session
from jini.expense_requests.models import (
    ExpenseRequest,
    ExternalPayee,
    ExternalPayeeEvent,
    ExternalPayeeMethod,
)
from jini.expense_requests.service import PATH, PayeeState, payees, states
from jini.expenses.payout import PayoutIn, PayoutOut
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.mail import NotificationTitle
from jini.policies import expense_requests as policy

router = APIRouter(tags=["expense-requests"])
DB = Annotated[Session, Depends(db_session, scope="function")]
logger = logging.getLogger("jini.expense_requests")
NOT_FOUND = {"code": "payee_not_found", "message": "Bénéficiaire introuvable."}


def refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def context_of(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


class PayeeOut(BaseModel):
    """Ce que tout demandeur voit : le nom et l'état, jamais les coordonnées."""

    id: uuid.UUID
    name: str
    kind: str
    status: str
    can_change: bool
    can_verify: bool
    can_archive: bool


class PayeeView(BaseModel):
    payees: list[PayeeOut]


class PayeeIn(BaseModel):
    name: str = Field(max_length=140)
    kind: Literal["company", "person"]
    contact: str | None = Field(default=None, max_length=140)
    # Aucun : payé en espèces ou avec la carte de l'entreprise.
    payout: PayoutIn | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("nom trop court")
        return value

    @field_validator("contact")
    @classmethod
    def _contact(cls, value: str | None) -> str | None:
        value = " ".join((value or "").split())
        if value and len(value) < 3:
            raise ValueError("contact trop court")
        return value or None


class ArchiveIn(BaseModel):
    reason: str = Field(max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("pourquoi trop court")
        return value


def payee_out(state: PayeeState, viewer: uuid.UUID, finance: frozenset[uuid.UUID]) -> PayeeOut:
    changeable = policy.may_change_payee(viewer, state.row.created_by, state.rule, finance)
    return PayeeOut(
        id=state.row.id,
        name=state.row.name,
        kind=state.row.kind,
        status=state.status.value,
        can_change=changeable.allowed,
        can_verify=policy.may_verify(viewer, state.rule, finance).allowed,
        can_archive=viewer in finance and not state.archived,
    )


def _lock(db: Session, payee_id: uuid.UUID) -> PayeeState:
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.external_payee.{payee_id}"},
    )
    found = payees(db, [payee_id]).get(payee_id)
    if found is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return found


def _add_method(
    db: Session, payee_id: uuid.UUID, body: PayoutIn, actor: uuid.UUID, at: datetime
) -> ExternalPayeeMethod:
    row = ExternalPayeeMethod(
        payee_id=payee_id,
        kind=body.kind,
        holder=body.holder,
        rib=body.rib,
        operator=body.operator,
        phone=body.phone,
        recorded_by=actor,
        recorded_at=at,
    )
    db.add(row)
    db.flush()
    return row


def _audit(
    request: Request,
    db: Session,
    session: CurrentSession,
    payee_id: uuid.UUID,
    action: str,
    at: datetime,
    after: dict[str, object] | None = None,
    reason: str | None = None,
) -> None:
    """Journal : le fait et des identifiants, jamais un nom ni des coordonnées."""
    record_event(
        db,
        category=Category.SECURITY,
        action=f"external_payee.{action}",
        actor_id=session.user_id,
        resource_type="external_payee",
        resource_id=payee_id,
        occurred_at=at,
        after=after,
        rationale=reason,
        context=context_of(request),
    )


def _ask_verification(request: Request, db: Session, state: PayeeState, at: datetime) -> None:
    role_holders = holders(db, at)
    waiting = role_holders.finance - {state.rule.recorded_by}
    if waiting:
        notify(
            db,
            request.app.state.mail_sender,
            waiting,
            NotificationTitle.PAYEE_TO_VERIFY,
            path=PATH,
        )
        return
    logger.warning("Bénéficiaire bloqué : aucun membre de la finance éligible")
    notify(
        db,
        request.app.state.mail_sender,
        role_holders.finance | role_holders.presidents,
        NotificationTitle.PAYEE_BLOCKED,
        path=PATH,
    )


@router.get("/expense-payees", response_model=PayeeView)
def list_payees(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUBMIT)],
    db: DB,
) -> PayeeView:
    finance = holders(db, now(request)).finance
    return PayeeView(
        payees=[
            payee_out(state, session.user_id, finance)
            for state in payees(db).values()
            if not state.archived
        ]
    )


@router.post("/expense-payees", response_model=PayeeOut, status_code=201)
def create_payee(
    request: Request,
    body: PayeeIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_SUBMIT, csrf=True)],
    db: DB,
) -> PayeeOut:
    instant = now(request)
    # Deux créations du même nom se suivent : une seule fiche, donc un seul RIB à vérifier.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('jini.external_payees', 0))"))
    same = select(ExternalPayee.id).where(func.lower(ExternalPayee.name) == body.name.lower())
    known = payees(db, list(db.scalars(same)))
    if any(not state.archived for state in known.values()):
        raise refused(409, "payee_exists", "Ce bénéficiaire existe déjà : choisissez-le.")
    row = ExternalPayee(
        name=body.name,
        kind=body.kind,
        contact=body.contact,
        created_by=session.user_id,
        created_at=instant,
    )
    db.add(row)
    db.flush()
    if body.payout is not None:
        _add_method(db, row.id, body.payout, session.user_id, instant)
    _audit(
        request,
        db,
        session,
        row.id,
        "created",
        instant,
        {"kind": row.kind, "method": body.payout.kind if body.payout else None},
    )
    db.commit()
    state = payees(db, [row.id])[row.id]
    _ask_verification(request, db, state, instant)
    return payee_out(state, session.user_id, holders(db, instant).finance)


@router.post("/expense-payees/{payee_id}/payout-method", response_model=PayeeOut, status_code=201)
def change_method(
    request: Request,
    payee_id: uuid.UUID,
    body: PayoutIn,
    session: Annotated[
        CurrentSession, requires(Permission.EXPENSES_SUBMIT, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> PayeeOut:
    instant = now(request)
    state = _lock(db, payee_id)
    role_holders = holders(db, instant)
    allowed = policy.may_change_payee(
        session.user_id, state.row.created_by, state.rule, role_holders.finance
    )
    if not allowed.allowed:
        raise refused(403, "payee_change_refused", allowed.reason or "Refusé.")
    method = _add_method(db, payee_id, body, session.user_id, instant)
    _audit(
        request,
        db,
        session,
        payee_id,
        "payout_method_changed",
        instant,
        {"kind": body.kind, "method_id": method.id},
    )
    db.commit()
    state = payees(db, [payee_id])[payee_id]
    notify(
        db,
        request.app.state.mail_sender,
        role_holders.finance | role_holders.presidents,
        NotificationTitle.PAYEE_CHANGED,
        path=PATH,
    )
    if not role_holders.finance - {session.user_id}:
        _ask_verification(request, db, state, instant)
    return payee_out(state, session.user_id, role_holders.finance)


def _event(
    request: Request,
    db: Session,
    session: CurrentSession,
    state: PayeeState,
    kind: Literal["verified", "archived"],
    reason: str | None,
) -> PayeeOut:
    instant = now(request)
    method_id = state.method.id if state.method else None
    db.add(
        ExternalPayeeEvent(
            payee_id=state.row.id,
            kind=kind,
            method_id=method_id,
            reason=reason,
            actor_id=session.user_id,
            occurred_at=instant,
        )
    )
    _audit(request, db, session, state.row.id, kind, instant, {"method_id": method_id}, reason)
    db.commit()
    after = payees(db, [state.row.id])[state.row.id]
    return payee_out(after, session.user_id, holders(db, instant).finance)


class VerifyIn(BaseModel):
    # Le moyen relu à l'écran : s'il a changé entre-temps, la vérification est refusée.
    method_id: uuid.UUID | None = None


@router.post("/expense-payees/{payee_id}/verify", response_model=PayeeOut)
def verify(
    request: Request,
    payee_id: uuid.UUID,
    body: VerifyIn,
    session: Annotated[
        CurrentSession, requires(Permission.EXPENSES_PAY, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> PayeeOut:
    state = _lock(db, payee_id)
    decision = policy.may_verify(session.user_id, state.rule, holders(db, now(request)).finance)
    if not decision.allowed:
        raise refused(403, "payee_verify_refused", decision.reason or "Refusé.")
    if body.method_id != (state.method.id if state.method else None):
        raise refused(409, "payee_changed", "Les coordonnées viennent de changer : relisez-les.")
    return _event(request, db, session, state, "verified", None)


@router.post("/expense-payees/{payee_id}/archive", response_model=PayeeOut)
def archive(
    request: Request,
    payee_id: uuid.UUID,
    body: ArchiveIn,
    session: Annotated[CurrentSession, requires(Permission.EXPENSES_PAY, csrf=True)],
    db: DB,
) -> PayeeOut:
    state = _lock(db, payee_id)
    if state.archived:
        raise refused(409, "payee_archived", "Ce bénéficiaire est déjà archivé.")
    if _in_use(request, db, payee_id):
        raise refused(409, "payee_in_use", "Une demande en cours utilise ce bénéficiaire.")
    return _event(request, db, session, state, "archived", body.reason)


class PayeePayoutOut(BaseModel):
    """Pour la finance seule : de quoi vérifier, puis payer."""

    method_id: uuid.UUID | None
    contact: str | None
    payout: PayoutOut | None


def _in_use(request: Request, db: Session, payee_id: uuid.UUID) -> bool:
    instant = now(request)
    rows = list(db.scalars(select(ExpenseRequest).where(ExpenseRequest.payee_id == payee_id)))
    found = states(db, rows, instant, current_settings(request, db))
    today = local_day(instant)
    return any(
        policy.status(state.policy, today) in policy.OPEN | policy.WAITING
        for state in found.values()
    )


@router.get("/expense-payees/{payee_id}/payout", response_model=PayeePayoutOut)
def read_payout(
    request: Request,
    payee_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.PAYOUT_READ)],
    db: DB,
) -> PayeePayoutOut:
    instant = now(request)
    state = payees(db, [payee_id]).get(payee_id)
    if state is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    # Minimisation : ouvert seulement quand il faut le lire, jamais pour l'historique.
    if state.status is not policy.PayeeStatus.TO_VERIFY and not _in_use(request, db, payee_id):
        raise refused(409, "payout_not_payable", "Aucun paiement en cours pour ce bénéficiaire.")
    method = state.method
    _audit(
        request,
        db,
        session,
        payee_id,
        "payout_method_read",
        instant,
        {"method_id": method.id if method else None},
    )
    db.commit()
    return PayeePayoutOut(
        method_id=method.id if method else None,
        contact=state.row.contact,
        payout=PayoutOut(
            kind=method.kind,
            holder=method.holder,
            rib=method.rib,
            operator=method.operator,
            phone=method.phone,
            recorded_at=method.recorded_at,
        )
        if method
        else None,
    )
