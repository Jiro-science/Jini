"""Arrivées et départs (SPEC §3.4, #19, #24).

- `POST /api/capital/shareholders/invite` : la finance ou le Président inscrivent un nouvel
  associé qui n'a pas encore de compte : compte Zitadel sans mot de passe, profil, ligne
  d'associé, puis invitation par un mail typé (le code n'est jamais écrit ni journalisé).
  Aucun droit n'est donné : la qualité découle d'une décision (§5.4) ou des actions effectives.
- `GET /api/people/{id}/departure` : ce qu'il faut réattribuer avant un départ (fonctions,
  qualités, validations attendues, engagements dont la personne est référente).
- `POST /api/people/{id}/departure` : le Président clôt le compte (Zitadel puis Jini) ; les
  fonctions de direction doivent d'abord prendre fin par une décision. Les sessions tombent à la
  requête suivante (compte inactif). Tracé, authentification récente.
"""

import logging
import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

import httpx2 as httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.orm import Session

from jini.assets.routes import assigned_to
from jini.audit.journal import Category, Context, record_event
from jini.capital.models import Shareholder
from jini.capital.service import CHAIN
from jini.commitments.models import Commitment
from jini.config import Settings
from jini.db.locks import one_at_a_time
from jini.db.session import db_session
from jini.identity.models import CapacityAssignment, FunctionAssignment, User
from jini.identity.permissions import Permission, requires
from jini.identity.roles import Function
from jini.identity.sessions import CurrentSession, now
from jini.identity.zitadel_accounts import AccountDirectory, ZitadelAccounts
from jini.identity.zitadel_config import ZitadelConfigError
from jini.mail import AccountInvitation, IdentityUserId, MailSendError
from jini.organisation.models import PersonProfile

logger = logging.getLogger("jini.people")
EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}")
router = APIRouter(tags=["people"])
DB = Annotated[Session, Depends(db_session, scope="function")]
# Fonctions qui ne prennent fin que par une décision (§5.4).
DIRECTION = {
    Function.PRESIDENT.value,
    Function.FINANCE.value,
    Function.DEPARTMENT_HEAD.value,
    Function.GENERAL_MANAGER.value,
}


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def directory(request: Request) -> AccountDirectory:
    """Client Zitadel de l'application (compte de service) ; faux client dans les tests."""
    state = request.app.state
    found = getattr(state, "account_directory", None)
    if found is None:
        settings: Settings = state.settings
        if settings.zitadel_service_token_file is None:
            raise _refused(503, "accounts_unavailable", "Comptes indisponibles pour l'instant.")
        found = ZitadelAccounts(settings)
        state.account_directory = found
    result: AccountDirectory = found
    return result


def _name(value: str) -> str:
    value = " ".join(value.split())
    if not 1 <= len(value) <= 80:
        raise ValueError("nom invalide")
    return value


class InviteIn(BaseModel):
    given_name: str = Field(max_length=80)
    family_name: str = Field(max_length=80)
    email: str = Field(max_length=254)
    kind: Literal["founder", "external_shareholder"]

    _names = field_validator("given_name", "family_name")(_name)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = value.strip().lower()
        if not EMAIL.fullmatch(value):
            raise ValueError("adresse invalide")
        return value


class InviteOut(BaseModel):
    shareholder_id: uuid.UUID
    user_id: uuid.UUID
    invited: bool


@router.post("/capital/shareholders/invite", response_model=InviteOut, status_code=201)
def invite_shareholder(
    request: Request,
    body: InviteIn,
    session: Annotated[
        CurrentSession, requires(Permission.SHAREHOLDERS_REGISTER, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> InviteOut:
    instant = now(request)
    email = body.email
    known = db.scalar(select(PersonProfile.user_id).where(PersonProfile.email == email))
    if known is not None:
        raise _refused(
            409, "person_exists", "Cette personne a déjà un compte : l'enregistrer directement."
        )
    accounts = directory(request)
    try:
        subject = accounts.ensure_person(body.given_name, body.family_name, email)
        activated = accounts.is_activated(subject)
    except (ZitadelConfigError, httpx.HTTPError, OSError) as exc:
        logger.warning("Compte non créé : %s", type(exc).__name__)
        raise _refused(502, "accounts_unavailable", "Création du compte impossible.") from exc
    if db.scalar(select(User.id).where(User.idp_subject == subject)) is not None:
        raise _refused(409, "person_exists", "Ce compte est déjà inscrit dans Jini.")
    user = User(idp_subject=subject, status="active", created_at=instant)
    db.add(user)
    db.flush()
    db.add(
        PersonProfile(
            user_id=user.id,
            given_name=body.given_name,
            family_name=body.family_name,
            email=email,
            created_at=instant,
            updated_at=instant,
        )
    )
    holder = Shareholder(
        user_id=user.id, kind=body.kind, registered_by=session.user_id, registered_at=instant
    )
    db.add(holder)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="shareholder.invited",
        actor_id=session.user_id,
        resource_type="shareholder",
        resource_id=holder.id,
        occurred_at=instant,
        after={"user_id": user.id, "kind": body.kind},
        context=_context(request),
        chain=CHAIN,
    )
    db.commit()
    invited = False
    if not activated:
        try:
            code = accounts.invitation_code(subject)
            request.app.state.mail_sender.send(
                (email,), AccountInvitation(IdentityUserId(subject), code)
            )
            invited = True
        except (ZitadelConfigError, MailSendError, ValueError, httpx.HTTPError) as exc:
            logger.warning("Invitation non envoyée : %s", type(exc).__name__)
    if invited:
        record_event(
            db,
            category=Category.SECURITY,
            action="account.invited",
            actor_id=session.user_id,
            resource_type="user",
            resource_id=user.id,
            occurred_at=instant,
        )
        db.commit()
    return InviteOut(shareholder_id=holder.id, user_id=user.id, invited=invited)


class Item(BaseModel):
    label: str
    detail: str | None = None


class Departure(BaseModel):
    user_id: uuid.UUID
    name: str
    active: bool
    # Fonctions de direction : à terminer par une décision avant le départ (bloquant).
    direction_functions: list[Item]
    other_functions: list[Item]
    capacities: list[Item]
    commitments: list[Item]
    assets: list[Item]
    can_close: bool


def _open(at: datetime) -> ColumnElement[bool]:
    return or_(FunctionAssignment.ended_at.is_(None), FunctionAssignment.ended_at > at)


def _departure(db: Session, user_id: uuid.UUID, at: datetime) -> Departure:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=404, detail={"code": "person_not_found", "message": "Introuvable."}
        )
    profile = db.get(PersonProfile, user_id)
    functions = list(
        db.scalars(
            select(FunctionAssignment).where(
                FunctionAssignment.user_id == user_id,
                _open(at),
                FunctionAssignment.started_at <= at,
            )
        )
    )
    capacities = list(
        db.scalars(
            select(CapacityAssignment).where(
                CapacityAssignment.user_id == user_id,
                or_(CapacityAssignment.ended_at.is_(None), CapacityAssignment.ended_at > at),
            )
        )
    )
    commitments = list(db.scalars(select(Commitment).where(Commitment.referent_id == user_id)))
    direction = [Item(label=f.function) for f in functions if f.function in DIRECTION]
    return Departure(
        user_id=user_id,
        name=f"{profile.given_name} {profile.family_name}" if profile else "",
        active=user.status == "active",
        direction_functions=direction,
        other_functions=[Item(label=f.function) for f in functions if f.function not in DIRECTION],
        capacities=[Item(label=c.capacity) for c in capacities],
        commitments=[Item(label=c.name) for c in commitments],
        assets=[Item(label=name) for name in assigned_to(db, user_id)],
        can_close=user.status == "active" and not direction,
    )


@router.get("/people/{user_id}/departure", response_model=Departure)
def departure_checklist(
    request: Request,
    user_id: uuid.UUID,
    _session: Annotated[CurrentSession, requires(Permission.PEOPLE_OFFBOARD)],
    db: DB,
) -> Departure:
    return _departure(db, user_id, now(request))


class DepartureIn(BaseModel):
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _why(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("pourquoi trop court")
        return value


@router.post("/people/{user_id}/departure", response_model=Departure)
def close_account(
    request: Request,
    user_id: uuid.UUID,
    body: DepartureIn,
    session: Annotated[
        CurrentSession, requires(Permission.PEOPLE_OFFBOARD, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> Departure:
    instant = now(request)
    if user_id == session.user_id:
        raise _refused(403, "departure_self", "Personne ne clôt son propre compte.")
    one_at_a_time(db, "departure", user_id)
    checklist = _departure(db, user_id, instant)
    if not checklist.active:
        raise _refused(409, "already_closed", "Ce compte est déjà clos.")
    if not checklist.can_close:
        raise _refused(
            409,
            "functions_to_end",
            "Mettre d'abord fin aux fonctions de direction par une décision.",
        )
    user = db.get(User, user_id)
    if user is None:
        raise _refused(404, "person_not_found", "Introuvable.")
    try:
        directory(request).deactivate(user.idp_subject)
    except (ZitadelConfigError, httpx.HTTPError, OSError) as exc:
        logger.warning("Compte non désactivé dans Zitadel : %s", type(exc).__name__)
        raise _refused(502, "accounts_unavailable", "Désactivation impossible.") from exc
    user.status = "disabled"
    for assignment in db.scalars(
        select(FunctionAssignment).where(
            FunctionAssignment.user_id == user_id,
            FunctionAssignment.ended_at.is_(None),
            FunctionAssignment.started_at < instant,
        )
    ):
        assignment.ended_at = instant
    record_event(
        db,
        category=Category.SECURITY,
        action="account.closed",
        actor_id=session.user_id,
        resource_type="user",
        resource_id=user_id,
        occurred_at=instant,
        rationale=body.rationale,
        context=_context(request),
    )
    db.flush()
    return _departure(db, user_id, instant)
