"""« À faire pour moi » (#22, SPEC §4.8) : les tâches de la personne connectée, calculées à chaque
lecture à partir des circuits (aucune liste à tenir à jour, donc jamais désynchronisée).

Uniquement ses propres tâches (périmètre) : ce qu'elle peut valider, ce à quoi elle peut
s'opposer (avec l'échéance), ses lignes du capital à vérifier, les signalements qu'elle traite,
l'initialisation à examiner, sa seconde passkey. Le tableau de bord court donne sa part du capital.
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.bootstrap.status import review_pending_for
from jini.capital.holdings import effective_shares
from jini.capital.models import CapitalLineVerification, CapitalMovement
from jini.capital.service import (
    as_policy,
    current_status,
    events_of,
    holders,
    objection_period,
    shareholder_users,
)
from jini.db.session import db_session
from jini.identity.permissions import (
    Permission,
    requires,
    roles_of,
    second_passkey_missing,
)
from jini.identity.sessions import CurrentSession, now
from jini.policies.capital import MovementStatus, may_oppose, may_validate, validated_at
from jini.reports.models import Report
from jini.reports.status import report_status

router = APIRouter(tags=["todo"])
DB = Annotated[Session, Depends(db_session)]


class Task(BaseModel):
    # Code stable (l'interface choisit le libellé) et lien interne.
    kind: str
    path: str
    resource_id: uuid.UUID | None
    due_at: datetime | None


class Dashboard(BaseModel):
    my_shares: int
    total_shares: int


class TodoOut(BaseModel):
    tasks: list[Task]
    dashboard: Dashboard


@router.get("/todo", response_model=TodoOut)
def todo(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.OWN_ACCOUNT_READ)],
    db: DB,
) -> TodoOut:
    instant = now(request)
    period = objection_period(request.app.state.settings.capital_objection_days)
    me = session.user_id
    tasks: list[Task] = []
    roles = roles_of(db, me, instant)
    if second_passkey_missing(roles, session.passkey_count):
        tasks.append(Task(kind="second_passkey", path="/account", resource_id=None, due_at=None))
    if review_pending_for(db, me):
        tasks.append(
            Task(kind="bootstrap_review", path="/initialisation", resource_id=None, due_at=None)
        )

    users = shareholder_users(db)
    role_holders = holders(db, instant)
    rows = list(db.scalars(select(CapitalMovement)))
    events = events_of(db, [row.id for row in rows])
    verified = set(
        db.scalars(
            select(CapitalLineVerification.movement_id).where(CapitalLineVerification.user_id == me)
        )
    )
    for row in rows:
        policy = as_policy(row, users, events[row.id])
        status = current_status(row, events[row.id], instant, period)
        if (
            status is MovementStatus.PROPOSED
            and may_validate(me, policy, role_holders, instant, period).allowed
        ):
            tasks.append(
                Task(kind="capital_validate", path="/capital", resource_id=row.id, due_at=None)
            )
        if may_oppose(me, policy, role_holders, instant, period).allowed:
            start = validated_at(policy)
            tasks.append(
                Task(
                    kind="capital_oppose_possible",
                    path="/capital",
                    resource_id=row.id,
                    due_at=start + period if start else None,
                )
            )
        if status is MovementStatus.EFFECTIVE and me in policy.parties and row.id not in verified:
            tasks.append(
                Task(kind="capital_verify", path="/capital", resource_id=row.id, due_at=None)
            )
    for report_id, handler in db.execute(select(Report.id, Report.handler_id)):
        if handler == me and report_status(db, report_id).value in ("open", "under_review"):
            tasks.append(
                Task(kind="report_handle", path="/capital", resource_id=report_id, due_at=None)
            )

    return TodoOut(
        tasks=tasks,
        dashboard=Dashboard(my_shares=effective_shares(db, me), total_shares=_total_shares(db)),
    )


def _total_shares(db: Session) -> int:
    """Actions effectives de tous les actionnaires (répartition, RG-06)."""
    return sum(max(effective_shares(db, user_id), 0) for user_id in shareholder_users(db).values())
