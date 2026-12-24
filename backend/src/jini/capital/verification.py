"""Vérification des lignes et signalements sur le capital (#86, SPEC §4.4, §5.2, §5.6, D20, D39).

- `POST /api/capital/movements/{id}/verify` : l'associé concerné confirme une ligne effective.
  Jamais de confirmation automatique : sans elle, la ligne reste « non vérifiée ».
- `POST /api/capital/movements/{id}/reports` : signaler (dispute, erreur, oubli), pourquoi
  obligatoire ; traité par un fondateur non concerné, désigné à tour de rôle et prévenu par mail.
- `GET /api/capital/reports` : les signalements que l'on voit (les siens, ceux qu'on traite ; tous
  pour un fondateur), avec leur fil de discussion.
- `POST /api/capital/reports/{id}/status` et `/messages` : examen, résolution ou rejet motivés ;
  la donnée signalée n'est jamais modifiée (une correction suit le circuit 5.2).
Chaque action passe dans la chaîne « capital ».
"""

import logging
import uuid
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.models import CapitalLineVerification, CapitalMovement, CapitalMovementEvent
from jini.capital.service import CHAIN, holders, shareholder_users
from jini.company_settings.service import current
from jini.db.locks import one_at_a_time
from jini.db.session import db_session
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.mail import JiniPath, MailSendError, NotificationAction, NotificationTitle
from jini.organisation.models import PersonProfile
from jini.policies.reports import (
    ReportStatus,
    choose_handler,
    may_change,
    may_report,
    may_report_now,
)
from jini.reports.models import Report, ReportChange, ReportMessage
from jini.reports.status import report_status

logger = logging.getLogger("jini.capital")

router = APIRouter(tags=["capital"])
DB = Annotated[Session, Depends(db_session, scope="function")]
NOT_FOUND = {"code": "not_found", "message": "Introuvable."}
OPEN_STATUSES = (ReportStatus.OPEN, ReportStatus.UNDER_REVIEW)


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


def _audit(
    request: Request,
    db: Session,
    session: CurrentSession,
    action: str,
    kind: str,
    resource: uuid.UUID,
    after: dict[str, object],
    reason: str | None = None,
) -> None:
    record_event(
        db,
        category=Category.BUSINESS,
        action=action,
        actor_id=session.user_id,
        resource_type=kind,
        resource_id=resource,
        occurred_at=now(request),
        after=after,
        rationale=reason,
        context=_context(request),
        chain=CHAIN,
    )


def _movement(db: Session, movement_id: uuid.UUID) -> CapitalMovement:
    row = db.get(CapitalMovement, movement_id)
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row


def _owners(row: CapitalMovement, users: dict[uuid.UUID, uuid.UUID]) -> set[uuid.UUID]:
    return {users[s] for s in (row.shareholder_id, row.from_shareholder_id) if s in users}


# --- Vérification ------------------------------------------------------------------------------


class VerifiedOut(BaseModel):
    movement_id: uuid.UUID
    verified_at: datetime


@router.post("/capital/movements/{movement_id}/verify", response_model=VerifiedOut)
def verify(
    request: Request,
    movement_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN, csrf=True)],
    db: DB,
) -> VerifiedOut:
    one_at_a_time(db, "capital_line", movement_id)
    row = _movement(db, movement_id)
    if session.user_id not in _owners(row, shareholder_users(db)):
        # Périmètre : seulement ses propres lignes, sans révéler les autres.
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    effective = db.scalar(
        select(CapitalMovementEvent.id).where(
            CapitalMovementEvent.movement_id == row.id, CapitalMovementEvent.kind == "effective"
        )
    )
    if effective is None:
        raise _refused(409, "line_not_effective", "Seule une ligne effective se vérifie.")
    if db.scalar(
        select(CapitalLineVerification.id).where(
            CapitalLineVerification.movement_id == row.id,
            CapitalLineVerification.user_id == session.user_id,
        )
    ):
        raise _refused(409, "line_already_verified", "Ligne déjà vérifiée.")
    instant = now(request)
    db.add(
        CapitalLineVerification(movement_id=row.id, user_id=session.user_id, verified_at=instant)
    )
    _audit(request, db, session, "capital_movement.verified", "capital_movement", row.id, {})
    return VerifiedOut(movement_id=row.id, verified_at=instant)


# --- Signalements ------------------------------------------------------------------------------


class ReportIn(BaseModel):
    kind: Literal["dispute", "error", "omission"]
    reason: str = Field(max_length=1000)

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str) -> str:
        return _clean(value)


class MessageOut(BaseModel):
    author: str
    body: str
    sent_at: datetime


class ReportOut(BaseModel):
    id: uuid.UUID
    movement_id: uuid.UUID
    kind: str
    reason: str
    status: str
    author: str
    handler: str | None
    # Personne d'éligible pour traiter : à porter au registre des décisions (§5.6).
    to_decision_register: bool
    created_at: datetime
    can_handle: bool
    messages: list[MessageOut]


class ReportList(BaseModel):
    reports: list[ReportOut]


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    rows = db.execute(
        select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name).where(
            PersonProfile.user_id.in_(ids)
        )
    ).all()
    return {u: f"{g} {f}" for u, g, f in rows}


@router.post("/capital/movements/{movement_id}/reports", response_model=ReportOut, status_code=201)
def report(
    request: Request,
    movement_id: uuid.UUID,
    body: ReportIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN, csrf=True)],
    db: DB,
) -> ReportOut:
    row = _movement(db, movement_id)
    instant = now(request)
    owners = _owners(row, shareholder_users(db))
    role_holders = holders(db, instant)
    decision = may_report(session.user_id, owners, role_holders.founders)
    if not decision.allowed:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    effective_at = db.scalar(
        select(CapitalMovementEvent.occurred_at).where(
            CapitalMovementEvent.movement_id == row.id,
            CapitalMovementEvent.kind == "effective",
        )
    )
    window = timedelta(days=current(request, db).capital_report_window_days)
    in_time = may_report_now(effective_at, instant, window)
    if not in_time.allowed:
        raise _refused(409, "report_window_closed", in_time.reason or "Délai écoulé.")
    # Concernés : auteur et valideur du mouvement, parties (§5.6).
    validators = set(
        db.scalars(
            select(CapitalMovementEvent.actor_id).where(
                CapitalMovementEvent.movement_id == row.id,
                CapitalMovementEvent.kind == "validated",
            )
        )
    )
    concerned = {row.proposed_by, *owners, *{v for v in validators if v}}
    # À tour de rôle : signalements EN COURS de chaque fondateur (§5.6).
    open_counts: dict[uuid.UUID, int] = {}
    for assigned_id, handler_id in db.execute(
        select(Report.id, Report.handler_id).where(Report.handler_id.is_not(None))
    ):
        if handler_id is not None and report_status(db, assigned_id) in OPEN_STATUSES:
            open_counts[handler_id] = open_counts.get(handler_id, 0) + 1
    handler = choose_handler(role_holders.founders, concerned, open_counts)
    item = Report(
        object_type="capital_movement",
        object_id=row.id,
        kind=body.kind,
        reason=body.reason,
        author_id=session.user_id,
        handler_id=handler,
        created_at=instant,
    )
    db.add(item)
    db.flush()
    _audit(
        request,
        db,
        session,
        "report.opened",
        "report",
        item.id,
        {"kind": body.kind, "movement_id": row.id},
        body.reason,
    )
    db.commit()
    _notify(request, db, handler)
    return _out(db, item, session.user_id)


def _notify(request: Request, db: Session, handler: uuid.UUID | None) -> None:
    if handler is None:
        logger.warning("Signalement sans fondateur éligible : à porter au registre des décisions")
        return
    email = db.scalar(select(PersonProfile.email).where(PersonProfile.user_id == handler))
    if not email:
        return
    try:
        request.app.state.mail_sender.send(
            (email,),
            NotificationAction(NotificationTitle.REPORT_ASSIGNED, JiniPath("/capital/registre")),
        )
    except MailSendError:
        logger.exception("Mail de signalement non envoyé")


def _out(db: Session, item: Report, viewer: uuid.UUID) -> ReportOut:
    messages = list(
        db.scalars(
            select(ReportMessage)
            .where(ReportMessage.report_id == item.id)
            .order_by(ReportMessage.sent_at)
        )
    )
    names = _names(
        db,
        {
            item.author_id,
            *([item.handler_id] if item.handler_id else []),
            *(m.author_id for m in messages),
        },
    )
    status = report_status(db, item.id)
    return ReportOut(
        id=item.id,
        movement_id=item.object_id,
        kind=item.kind,
        reason=item.reason,
        status=status.value,
        author=names.get(item.author_id, ""),
        handler=names.get(item.handler_id) if item.handler_id else None,
        to_decision_register=item.handler_id is None,
        created_at=item.created_at,
        can_handle=item.handler_id == viewer and status in OPEN_STATUSES,
        messages=[
            MessageOut(author=names.get(m.author_id, ""), body=m.body, sent_at=m.sent_at)
            for m in messages
        ],
    )


def _visible(db: Session, item: Report, user_id: uuid.UUID, founders: frozenset[uuid.UUID]) -> bool:
    return user_id in (item.author_id, item.handler_id) or user_id in founders


@router.get("/capital/reports", response_model=ReportList)
def reports(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN)],
    db: DB,
) -> ReportList:
    founders = holders(db, now(request)).founders
    items = db.scalars(select(Report).order_by(Report.created_at.desc()).limit(200))
    return ReportList(
        reports=[
            _out(db, i, session.user_id)
            for i in items
            if _visible(db, i, session.user_id, founders)
        ]
    )


class StatusIn(BaseModel):
    status: Literal["under_review", "resolved", "rejected"]
    reason: str | None = Field(default=None, max_length=1000)


class MessageIn(BaseModel):
    body: str = Field(max_length=2000)

    @field_validator("body")
    @classmethod
    def _body(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("message vide")
        return value


def _report(db: Session, report_id: uuid.UUID) -> Report:
    item = db.get(Report, report_id)
    if item is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return item


@router.post("/capital/reports/{report_id}/status", response_model=ReportOut)
def change_status(
    request: Request,
    report_id: uuid.UUID,
    body: StatusIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN, csrf=True)],
    db: DB,
) -> ReportOut:
    one_at_a_time(db, "report", report_id)
    item = _report(db, report_id)
    target = ReportStatus(body.status)
    reason = " ".join((body.reason or "").split()) or None
    if target is not ReportStatus.UNDER_REVIEW and (reason is None or len(reason) < 3):
        raise _refused(422, "reason_required", "Un motif est obligatoire pour clore.")
    decision = may_change(session.user_id, item.handler_id, report_status(db, item.id), target)
    if not decision.allowed:
        raise _refused(403, "report_change_refused", decision.reason or "Refusé.")
    db.add(
        ReportChange(
            report_id=item.id,
            status=target.value,
            actor_id=session.user_id,
            reason=reason,
            occurred_at=now(request),
        )
    )
    db.flush()
    _audit(request, db, session, f"report.{target.value}", "report", item.id, {}, reason)
    return _out(db, item, session.user_id)


@router.post("/capital/reports/{report_id}/messages", response_model=ReportOut)
def add_message(
    request: Request,
    report_id: uuid.UUID,
    body: MessageIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN, csrf=True)],
    db: DB,
) -> ReportOut:
    item = _report(db, report_id)
    if not _visible(db, item, session.user_id, holders(db, now(request)).founders):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    db.add(
        ReportMessage(
            report_id=item.id, author_id=session.user_id, body=body.body, sent_at=now(request)
        )
    )
    db.flush()
    return _out(db, item, session.user_id)
