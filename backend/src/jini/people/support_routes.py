"""Aider les comptes (SPEC §3.2, ADR-0062), pour l'administrateur technique.

- `GET /api/people/accounts` : état technique de chaque compte (actif, dernière connexion, passkeys,
  invitation en attente), sans aucune donnée métier : ni rôle, ni adresse ;
- `POST /api/people/{id}/invitation` : renvoyer une invitation jamais utilisée ;
- `POST /api/people/{id}/department` : rattacher un employé sans pouvoir à un autre pôle.

Menaces : reprendre le compte d'un autre (l'invitation part à l'adresse enregistrée, et seulement
si la personne ne s'est jamais connectée : un compte bloqué suit l'ADR-0052) ; déplacer quelqu'un
qui a un pouvoir, ou soi-même, pour voir un autre pôle (`may_move_employee`) ; agir sans être vu
(journal d'audit, mail au Président et aux fondateurs).
"""

import uuid
from datetime import datetime
from typing import Annotated

import httpx2 as httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.capital.notify import notify
from jini.db.locks import one_at_a_time
from jini.http.rate_limit import RateLimit
from jini.identity.models import FunctionAssignment, User, UserSession
from jini.identity.permissions import Permission, requires, roles_of
from jini.identity.roles import Function
from jini.identity.sessions import CurrentSession, now
from jini.identity.zitadel_config import ZitadelConfigError
from jini.mail import JiniPath, NotificationTitle
from jini.organisation.models import Department, PersonProfile
from jini.people.routes import DB, _context, _refused, directory
from jini.people.signup_routes import _invite, overseers
from jini.policies.decisions import Person, may_move_employee

router = APIRouter(tags=["people"])
# Un mail part à chaque fois : par administrateur.
invitation_limit = RateLimit(maximum=10, window_seconds=600)


class AccountLine(BaseModel):
    user_id: uuid.UUID
    name: str
    status: str
    last_login_at: datetime | None
    # Relevé à la dernière connexion ; None : jamais connecté, ou inconnu.
    passkey_count: int | None
    invitation_pending: bool
    # Pôle d'un employé sans pouvoir, le seul qu'il puisse déplacer ; None sinon.
    movable_from: uuid.UUID | None


class DepartmentLine(BaseModel):
    id: uuid.UUID
    name: str


class AccountList(BaseModel):
    accounts: list[AccountLine]
    departments: list[DepartmentLine]


class Sent(BaseModel):
    sent: bool


class MoveIn(BaseModel):
    department_id: uuid.UUID


def _places(db: Session, at: datetime) -> dict[uuid.UUID, list[FunctionAssignment]]:
    found: dict[uuid.UUID, list[FunctionAssignment]] = {}
    for row in db.scalars(
        select(FunctionAssignment).where(
            FunctionAssignment.started_at <= at,
            or_(FunctionAssignment.ended_at.is_(None), FunctionAssignment.ended_at > at),
        )
    ):
        found.setdefault(row.user_id, []).append(row)
    return found


def _decided(held: list[FunctionAssignment]) -> bool:
    """Seul un rattachement fait par un administrateur technique se change ici."""
    return len(held) != 1 or bool(held[0].decision_id or held[0].bootstrap_run_id)


def _never_used(user: User) -> bool:
    return user.status in ("active", "pending") and user.last_login_at is None


@router.get("/people/accounts", response_model=AccountList)
def accounts(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.ACCOUNTS_SUPPORT)],
    db: DB,
) -> AccountList:
    at = now(request)
    places = _places(db, at)
    passkeys = {
        uid: count
        for uid, count in db.execute(
            select(UserSession.user_id, UserSession.passkey_count)
            .ext(distinct_on(UserSession.user_id))
            .order_by(UserSession.user_id, UserSession.created_at.desc())
        )
    }
    rows = db.execute(
        select(User, PersonProfile)
        .join(PersonProfile, PersonProfile.user_id == User.id)
        .order_by(PersonProfile.family_name, PersonProfile.given_name, User.id)
    ).all()

    def movable(user: User) -> uuid.UUID | None:
        held = places.get(user.id, [])
        # Une seule fonction, employé : le détail des autres ne se dit pas ici.
        if user.status != "active" or user.id == session.user_id or _decided(held):
            return None
        return held[0].department_id if held[0].function == Function.EMPLOYEE.value else None

    return AccountList(
        accounts=[
            AccountLine(
                user_id=user.id,
                name=f"{profile.given_name} {profile.family_name}",
                status=user.status,
                last_login_at=user.last_login_at,
                passkey_count=passkeys.get(user.id),
                invitation_pending=_never_used(user),
                movable_from=movable(user),
            )
            for user, profile in rows
        ],
        departments=[
            DepartmentLine(id=d.id, name=d.name)
            for d in db.scalars(
                select(Department).where(Department.active).order_by(Department.name)
            )
        ],
    )


@router.post("/people/{user_id}/invitation", response_model=Sent)
def resend_invitation(
    request: Request,
    user_id: uuid.UUID,
    session: Annotated[
        CurrentSession, requires(Permission.ACCOUNTS_SUPPORT, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> Sent:
    invitation_limit.hit(str(session.user_id))
    user, profile = db.get(User, user_id), db.get(PersonProfile, user_id)
    if user is None or profile is None or not profile.email:
        raise _refused(404, "person_not_found", "Introuvable.")
    used = _refused(409, "invitation_used", "Cette personne a déjà activé son compte.")
    if not _never_used(user):
        raise used
    try:
        activated = directory(request).is_activated(user.idp_subject)
    except (ZitadelConfigError, httpx.HTTPError, OSError) as exc:
        raise _refused(502, "accounts_unavailable", "Les comptes ne répondent pas.") from exc
    if activated:
        raise used
    if not _invite(request, user, profile.email):
        raise _refused(502, "accounts_unavailable", "Invitation non envoyée : réessayez.")
    record_event(
        db,
        category=Category.SECURITY,
        action="account.invited",
        actor_id=session.user_id,
        resource_type="user",
        resource_id=user_id,
        occurred_at=now(request),
        context=_context(request),
    )
    return Sent(sent=True)


@router.post("/people/{user_id}/department", response_model=Sent)
def move_employee(
    request: Request,
    user_id: uuid.UUID,
    body: MoveIn,
    session: Annotated[
        CurrentSession, requires(Permission.ACCOUNTS_SUPPORT, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> Sent:
    at = now(request)
    one_at_a_time(db, "departure", user_id)
    user = db.get(User, user_id)
    if user is None or user.status != "active":
        raise _refused(404, "person_not_found", "Introuvable.")

    def person(uid: uuid.UUID) -> Person:
        roles = roles_of(db, uid, at)
        return Person(uid, roles.functions, roles.capacities)

    held = _places(db, at).get(user_id, [])
    allowed = may_move_employee(person(session.user_id), person(user_id), decided=_decided(held))
    if not allowed.allowed:
        raise _refused(403, "employee_move_refused", f"{allowed.reason}.")
    department = db.get(Department, body.department_id)
    if department is None or not department.active:
        raise _refused(422, "department_not_found", "Pôle introuvable.")
    [place] = held
    if place.department_id == department.id:
        return Sent(sent=False)
    before = place.department_id
    # Rien ne s'efface : l'ancien rattachement prend fin, un nouveau commence.
    place.ended_at = at
    db.flush()
    db.add(
        FunctionAssignment(
            user_id=user_id,
            function=Function.EMPLOYEE.value,
            department_id=department.id,
            started_at=at,
        )
    )
    db.flush()
    record_event(
        db,
        category=Category.SECURITY,
        action="employee.moved",
        actor_id=session.user_id,
        resource_type="user",
        resource_id=user_id,
        occurred_at=at,
        before={"department_id": before},
        after={"department_id": department.id},
        context=_context(request),
    )
    db.commit()
    notify(
        db,
        request.app.state.mail_sender,
        overseers(db, at),
        NotificationTitle.EMPLOYEE_MOVED,
        path=JiniPath("/directory"),
    )
    return Sent(sent=True)
