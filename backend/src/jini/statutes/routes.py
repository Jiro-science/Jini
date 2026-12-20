"""Paramètres statutaires : routes (SPEC §7.1, circuit 5.5, D37).

- `GET /api/statutes` : le catalogue, la valeur en vigueur de chaque paramètre et les
  propositions ; pour qui voit tout le capital (fondateurs, Président, finance).
- `POST /api/statutes/changes` : proposer une valeur, liée à une décision **effective** du
  registre (finance ; recours : Président, `policies.capital`).
- `POST /api/statutes/changes/{id}/validate|reject|oppose` : circuit 5.2 (authentification
  récente, RG-22) ; validation et effet ancrés immédiatement.
Aucune valeur n'est imposée : tant qu'un paramètre n'a pas de valeur effective, le mécanisme
qui en dépend reste bloqué (par exemple les dividendes sans réserve légale).
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Context
from jini.capital.circuit import act, as_policy, events_of, record, status_of
from jini.capital.program_routes import decision_effective
from jini.capital.service import holders, objection_period
from jini.db.session import db_session
from jini.decisions.models import Decision
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.policies.capital import (
    EventKind,
    MovementStatus,
    may_oppose,
    may_propose,
    may_validate,
)
from jini.policies.statutes import CATALOG, normalize
from jini.statutes.models import StatutoryChange
from jini.statutes.service import CIRCUIT, in_force, objection_days

router = APIRouter(tags=["statutes"])
DB = Annotated[Session, Depends(db_session, scope="function")]


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _period(request: Request, db: Session) -> timedelta:
    return objection_period(objection_days(db, request.app.state.settings))


def _text(value: str) -> str:
    value = " ".join(value.split())
    if len(value) < 3:
        raise ValueError("texte trop court")
    return value


class ParameterOut(BaseModel):
    key: str
    kind: str
    choices: list[str]
    suggestion: str | None
    value: str | None
    since: datetime | None


class ChangeOut(BaseModel):
    id: uuid.UUID
    key: str
    value: str
    decision_title: str
    rationale: str
    proposed_at: datetime
    status: str
    can_validate: bool
    can_oppose: bool


class DecisionRef(BaseModel):
    id: uuid.UUID
    title: str
    decided_on: date


class StatutesView(BaseModel):
    parameters: list[ParameterOut]
    changes: list[ChangeOut]
    can_propose: bool
    decisions: list[DecisionRef]


def effective_decisions(db: Session, at: datetime) -> list[DecisionRef]:
    rows = db.scalars(select(Decision).order_by(Decision.decided_on.desc()).limit(200))
    return [
        DecisionRef(id=d.id, title=d.title, decided_on=d.decided_on)
        for d in rows
        if decision_effective(db, d, at)
    ]


@router.get("/statutes", response_model=StatutesView)
def statutes(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ)],
    db: DB,
) -> StatutesView:
    instant, period = now(request), _period(request, db)
    values = in_force(db, instant, period)
    role_holders = holders(db, instant)
    rows = db.scalars(select(StatutoryChange).order_by(StatutoryChange.proposed_at.desc())).all()
    events = events_of(db, CIRCUIT, [row.id for row in rows])
    titles = {d: t for d, t in db.execute(select(Decision.id, Decision.title))}
    changes = []
    for row in rows:
        policy = as_policy(row, events[row.id])
        changes.append(
            ChangeOut(
                id=row.id,
                key=row.key,
                value=row.value,
                decision_title=titles.get(row.decision_id, ""),
                rationale=row.rationale,
                proposed_at=row.proposed_at,
                status=status_of(row, events[row.id], instant, period),
                can_validate=may_validate(
                    session.user_id, policy, role_holders, instant, period
                ).allowed,
                can_oppose=may_oppose(
                    session.user_id, policy, role_holders, instant, period
                ).allowed,
            )
        )
    can_propose = may_propose(session.user_id, frozenset(), role_holders).allowed
    return StatutesView(
        parameters=[
            ParameterOut(
                key=p.key,
                kind=p.kind.value,
                choices=list(p.choices),
                suggestion=p.suggestion,
                value=values[p.key].value if p.key in values else None,
                since=values[p.key].since if p.key in values else None,
            )
            for p in CATALOG
        ],
        changes=changes,
        can_propose=can_propose,
        decisions=effective_decisions(db, instant) if can_propose else [],
    )


class ChangeIn(BaseModel):
    key: str = Field(max_length=64)
    value: str = Field(max_length=500)
    decision_id: uuid.UUID
    rationale: str = Field(max_length=500)

    _rationale = field_validator("rationale")(_text)


class ActionOut(BaseModel):
    id: uuid.UUID
    status: str


@router.post("/statutes/changes", response_model=ActionOut, status_code=201)
def propose(
    request: Request,
    body: ChangeIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_PROPOSE, csrf=True)],
    db: DB,
) -> ActionOut:
    instant = now(request)
    allowed = may_propose(session.user_id, frozenset(), holders(db, instant))
    if not allowed.allowed:
        raise _refused(403, "statutory_change_propose_refused", allowed.reason or "Refusé.")
    value = normalize(body.key, body.value)
    if value is None:
        raise _refused(422, "statutory_value_invalid", "Valeur non valable pour ce paramètre.")
    decision = db.get(Decision, body.decision_id)
    if decision is None or not decision_effective(db, decision, instant):
        raise _refused(422, "decision_not_effective", "Choisir une décision effective.")
    row = StatutoryChange(
        key=body.key,
        value=value,
        decision_id=decision.id,
        rationale=body.rationale,
        proposed_by=session.user_id,
        proposed_at=instant,
    )
    db.add(row)
    db.flush()
    # Chaîne : la clé (code du catalogue) et la décision, jamais la valeur libre.
    record(
        db,
        CIRCUIT,
        row.id,
        "proposed",
        actor=session.user_id,
        at=instant,
        context=_context(request),
        after={"key": row.key, "decision_id": str(decision.id)},
    )
    return ActionOut(id=row.id, status=MovementStatus.PROPOSED.value)


class ReasonIn(BaseModel):
    reason: str = Field(max_length=500)

    _reason = field_validator("reason")(_text)


def _act(
    request: Request,
    db: Session,
    session: CurrentSession,
    change_id: uuid.UUID,
    kind: EventKind,
    reason: str | None,
) -> ActionOut:
    status = act(
        request,
        db,
        session,
        CIRCUIT,
        change_id,
        kind,
        reason,
        _period(request, db),
        _context(request),
    )
    return ActionOut(id=change_id, status=status)


@router.post("/statutes/changes/{change_id}/validate", response_model=ActionOut)
def validate(
    request: Request,
    change_id: uuid.UUID,
    session: Annotated[
        CurrentSession, requires(Permission.CAPITAL_VALIDATE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ActionOut:
    return _act(request, db, session, change_id, EventKind.VALIDATED, None)


@router.post("/statutes/changes/{change_id}/reject", response_model=ActionOut)
def reject(
    request: Request,
    change_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[
        CurrentSession, requires(Permission.CAPITAL_VALIDATE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ActionOut:
    return _act(request, db, session, change_id, EventKind.REJECTED, body.reason)


@router.post("/statutes/changes/{change_id}/oppose", response_model=ActionOut)
def oppose(
    request: Request,
    change_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[
        CurrentSession, requires(Permission.CAPITAL_OPPOSE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ActionOut:
    return _act(request, db, session, change_id, EventKind.OPPOSED, body.reason)
