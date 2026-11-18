"""Registre des décisions, version minimale (#17, ADR-0017, SPEC §5.2, §5.4).

- `GET /api/decisions` : fondateurs, Président et finance (l'associé extérieur ne le voit pas).
- `POST /api/decisions` : inscrire (Président : effet immédiat ; finance : effet à la
  confirmation du Président). Règles de `jini.policies.decisions`.
- `POST /api/decisions/{id}/confirm` : le Président, jamais l'auteur de l'inscription.
Effet possible : lever ou annuler un mouvement de capital suspendu (§5.2). Inscription et effet
sont chaînés (« capital ») et ancrés immédiatement. Actions sensibles : authentification récente.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.models import CapitalMovement
from jini.capital.service import (
    CHAIN,
    as_policy,
    events_of,
    holders,
    objection_period,
    record,
    shareholder_users,
)
from jini.db.session import db_session
from jini.decisions.models import Decision, DecisionConfirmation
from jini.files.models import StoredFile
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.integrity.anchoring import request_anchor
from jini.organisation.models import PersonProfile
from jini.policies.capital import EventKind, may_resolve
from jini.statutes.service import objection_days

router = APIRouter(tags=["decisions"])
DB = Annotated[Session, Depends(db_session)]
NOT_FOUND = {"code": "decision_not_found", "message": "Décision introuvable."}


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


class DecisionIn(BaseModel):
    decided_on: date
    title: str = Field(max_length=200)
    summary: str = Field(max_length=2000)
    file_id: uuid.UUID | None = None
    capital_movement_id: uuid.UUID | None = None
    capital_outcome: Literal["lift", "cancel"] | None = None

    @field_validator("title", "summary")
    @classmethod
    def _text(cls, value: str) -> str:
        return _clean(value)

    @model_validator(mode="after")
    def _effect(self) -> "DecisionIn":
        if (self.capital_movement_id is None) != (self.capital_outcome is None):
            raise ValueError("un effet sur le capital désigne le mouvement et l'issue")
        return self


class DecisionOut(BaseModel):
    id: uuid.UUID
    decided_on: date
    title: str
    summary: str
    file_id: uuid.UUID | None
    capital_movement_id: uuid.UUID | None
    capital_outcome: str | None
    recorded_by: str
    recorded_at: datetime
    effective: bool
    can_confirm: bool


class DecisionList(BaseModel):
    decisions: list[DecisionOut]


def _confirmed(db: Session, decision_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(DecisionConfirmation.id).where(DecisionConfirmation.decision_id == decision_id)
        )
        is not None
    )


def _out(
    db: Session, row: Decision, viewer: uuid.UUID, presidents: frozenset[uuid.UUID]
) -> DecisionOut:
    name = db.execute(
        select(PersonProfile.given_name, PersonProfile.family_name).where(
            PersonProfile.user_id == row.recorded_by
        )
    ).first()
    effective = row.recorded_by in presidents or _confirmed(db, row.id)
    return DecisionOut(
        id=row.id,
        decided_on=row.decided_on,
        title=row.title,
        summary=row.summary,
        file_id=row.file_id,
        capital_movement_id=row.capital_movement_id,
        capital_outcome=row.capital_outcome,
        recorded_by=f"{name[0]} {name[1]}" if name else "",
        recorded_at=row.recorded_at,
        effective=effective,
        can_confirm=not effective and viewer in presidents and viewer != row.recorded_by,
    )


def _apply(request: Request, db: Session, row: Decision, actor: uuid.UUID) -> None:
    """La décision prend effet : levée ou annulation du mouvement suspendu, chaînée et ancrée."""
    instant = now(request)
    request_anchor(db, "decision.effective", instant)
    if row.capital_movement_id is None:
        return
    movement = db.get(CapitalMovement, row.capital_movement_id)
    if movement is None:
        raise _refused(422, "movement_not_found", "Mouvement introuvable.")
    period = objection_period(objection_days(db, request.app.state.settings))
    policy = as_policy(movement, shareholder_users(db), events_of(db, [movement.id])[movement.id])
    decision = may_resolve(policy, instant, period)
    if not decision.allowed:
        raise _refused(409, "movement_not_suspended", decision.reason or "Refusé.")
    kind = EventKind.LIFTED if row.capital_outcome == "lift" else EventKind.CANCELLED
    record(db, movement, kind, actor=actor, at=instant, reason=f"Décision du {row.decided_on}")


@router.get("/decisions", response_model=DecisionList)
def decisions(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.DECISIONS_READ)],
    db: DB,
) -> DecisionList:
    presidents = holders(db, now(request)).presidents
    rows = db.scalars(select(Decision).order_by(Decision.decided_on.desc()).limit(500))
    return DecisionList(decisions=[_out(db, r, session.user_id, presidents) for r in rows])


@router.post("/decisions", response_model=DecisionOut, status_code=201)
def record_decision(
    request: Request,
    body: DecisionIn,
    session: Annotated[
        CurrentSession, requires(Permission.DECISIONS_RECORD, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> DecisionOut:
    instant = now(request)
    role_holders = holders(db, instant)
    # ADR-0017 : le Président ou la finance inscrivent (la présidence, par un fondateur : à venir).
    if session.user_id not in role_holders.presidents | role_holders.finance:
        raise _refused(403, "decision_record_refused", "Le Président ou la finance inscrivent.")
    if body.decided_on > instant.date():
        raise _refused(422, "decision_in_future", "Une décision ne peut pas être datée du futur.")
    if body.file_id is not None:
        owner = db.scalar(select(StoredFile.uploaded_by).where(StoredFile.id == body.file_id))
        if owner != session.user_id:
            raise _refused(422, "file_not_found", "Document introuvable.")
    if (
        body.capital_movement_id is not None
        and db.get(CapitalMovement, body.capital_movement_id) is None
    ):
        raise _refused(422, "movement_not_found", "Mouvement introuvable.")
    row = Decision(
        decided_on=body.decided_on,
        title=body.title,
        summary=body.summary,
        file_id=body.file_id,
        capital_movement_id=body.capital_movement_id,
        capital_outcome=body.capital_outcome,
        recorded_by=session.user_id,
        recorded_at=instant,
    )
    db.add(row)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="decision.recorded",
        actor_id=session.user_id,
        resource_type="decision",
        resource_id=row.id,
        occurred_at=instant,
        after={"capital_movement_id": row.capital_movement_id, "outcome": row.capital_outcome},
        rationale=row.title,
        context=_context(request),
        chain=CHAIN,
    )
    if session.user_id in role_holders.presidents:
        _apply(request, db, row, session.user_id)
    return _out(db, row, session.user_id, role_holders.presidents)


@router.post("/decisions/{decision_id}/confirm", response_model=DecisionOut)
def confirm(
    request: Request,
    decision_id: uuid.UUID,
    session: Annotated[
        CurrentSession, requires(Permission.DECISIONS_RECORD, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> DecisionOut:
    row = db.get(Decision, decision_id)
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    presidents = holders(db, now(request)).presidents
    if session.user_id not in presidents or session.user_id == row.recorded_by:
        raise _refused(403, "decision_confirm_refused", "Le Président confirme, jamais l'auteur.")
    if row.recorded_by in presidents or _confirmed(db, row.id):
        raise _refused(409, "decision_already_effective", "Décision déjà effective.")
    db.add(
        DecisionConfirmation(
            decision_id=row.id, confirmed_by=session.user_id, confirmed_at=now(request)
        )
    )
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="decision.confirmed",
        actor_id=session.user_id,
        resource_type="decision",
        resource_id=row.id,
        occurred_at=now(request),
        context=_context(request),
        chain=CHAIN,
    )
    _apply(request, db, row, session.user_id)
    return _out(db, row, session.user_id, presidents)
