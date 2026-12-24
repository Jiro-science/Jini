"""Inscription (SPEC §3.4, #19, D33, D52, ADR-0017).

- `POST /api/people/signup-links` : la finance ou le Président créent un lien d'inscription à
  durée limitée (réglage `signup_link_days`), pour un futur associé ou employé ;
- `GET /api/signup/{token}`, `POST /api/signup/{token}` (publics, débit limité) : la personne
  crée son compte ; il reste **en attente**, sans droit ni accès, jusqu'à une décision du
  registre qui lui donne une qualité ou une fonction ;
- `GET /api/people/pending` : les comptes en attente, pour les inscrire dans une décision ;
- `POST /api/people/employees` : l'administrateur technique inscrit un employé sans pouvoir,
  rattaché à un pôle (D52, ADR-0062) ; le Président et les fondateurs sont prévenus.
Doublons (adresse déjà connue) et liens inconnus, expirés ou déjà servis : refusés avec un motif.
"""

import hashlib
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Annotated, Literal

import httpx2 as httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.notify import notify
from jini.capital.service import holders
from jini.company_settings.service import current
from jini.db.session import db_session
from jini.entries import EntryModel
from jini.http.rate_limit import RateLimit
from jini.identity.models import FunctionAssignment, User
from jini.identity.permissions import PUBLIC, Permission, requires, roles_of
from jini.identity.roles import Function
from jini.identity.sessions import CurrentSession, now
from jini.identity.zitadel_config import ZitadelConfigError
from jini.mail import AccountInvitation, IdentityUserId, JiniPath, MailSendError, NotificationTitle
from jini.organisation.models import Department, PersonProfile
from jini.people.models import SignupLink, SignupUse
from jini.people.routes import directory
from jini.policies import decisions as decision_policy

router = APIRouter(tags=["people"])
DB = Annotated[Session, Depends(db_session, scope="function")]
logger = logging.getLogger("jini.people")
EMAIL = re.compile(
    r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}$"
)
NAME = re.compile(r"^[^\W\d_][\w' -]{0,79}$", re.UNICODE)
INVALID_LINK = {"code": "signup_link_invalid", "message": "Lien d'inscription invalide ou expiré."}


async def signup_rate_limit(request: Request) -> None:
    """Pages publiques d'inscription : 10 requêtes par 10 minutes et par adresse."""
    state = request.app.state
    limit: RateLimit | None = getattr(state, "signup_rate_limit", None)
    if limit is None:
        limit = RateLimit(10, 600)
        state.signup_rate_limit = limit
    await limit(request)


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


class LinkIn(BaseModel):
    purpose: Literal["shareholder", "employee"]
    note: str | None = Field(default=None, max_length=160)


class LinkOut(BaseModel):
    url: str
    expires_at: datetime


class PersonIn(EntryModel):
    given_name: str = Field(min_length=1, max_length=80)
    family_name: str = Field(min_length=1, max_length=80)
    email: str = Field(max_length=254)


class SignupView(BaseModel):
    purpose: str
    expires_at: datetime


class SignedUp(BaseModel):
    status: str


class PendingPerson(BaseModel):
    user_id: uuid.UUID
    name: str
    purpose: str | None
    signed_up_at: datetime


class PendingList(BaseModel):
    people: list[PendingPerson]


class EmployeeIn(PersonIn):
    department_id: uuid.UUID


class EmployeeOut(BaseModel):
    user_id: uuid.UUID
    invited: bool


def overseers(db: Session, at: datetime) -> frozenset[uuid.UUID]:
    """Prévenus de ce que fait l'administrateur technique (ADR-0062)."""
    held = holders(db, at)
    return frozenset(held.presidents) | frozenset(held.founders)


def _clean_person(body: PersonIn) -> tuple[str, str, str]:
    given, family = " ".join(body.given_name.split()), " ".join(body.family_name.split())
    email = body.email.strip().lower()
    if not (NAME.match(given) and NAME.match(family) and EMAIL.match(email)):
        raise _refused(422, "person_invalid", "Prénom, nom ou adresse invalide.")
    return given, family, email


def _create_account(
    request: Request, db: Session, given: str, family: str, email: str, status: str, at: datetime
) -> tuple[User, bool]:
    """Compte Zitadel et Jini ; refuse un doublon. Renvoie le compte et s'il faut l'inviter."""
    if db.scalar(select(PersonProfile.user_id).where(PersonProfile.email == email)) is not None:
        raise _refused(409, "person_exists", "Cette adresse a déjà un compte dans Jini.")
    accounts = directory(request)
    try:
        subject = accounts.ensure_person(given, family, email)
        activated = accounts.is_activated(subject)
    except (ZitadelConfigError, httpx.HTTPError, OSError) as exc:
        logger.warning("Compte non créé : %s", type(exc).__name__)
        raise _refused(502, "accounts_unavailable", "Création du compte impossible.") from exc
    if db.scalar(select(User.id).where(User.idp_subject == subject)) is not None:
        raise _refused(409, "person_exists", "Ce compte est déjà inscrit dans Jini.")
    user = User(idp_subject=subject, status=status, created_at=at)
    db.add(user)
    db.flush()
    db.add(
        PersonProfile(
            user_id=user.id,
            given_name=given,
            family_name=family,
            email=email,
            created_at=at,
            updated_at=at,
        )
    )
    db.flush()
    return user, not activated


def _invite(request: Request, user: User, email: str) -> bool:
    try:
        code = directory(request).invitation_code(user.idp_subject)
        request.app.state.mail_sender.send(
            (email,), AccountInvitation(IdentityUserId(user.idp_subject), code)
        )
    except (ZitadelConfigError, MailSendError, ValueError, httpx.HTTPError) as exc:
        logger.warning("Invitation non envoyée : %s", type(exc).__name__)
        return False
    return True


@router.post("/people/signup-links", response_model=LinkOut, status_code=201)
def create_link(
    request: Request,
    body: LinkIn,
    session: Annotated[
        CurrentSession, requires(Permission.SHAREHOLDERS_REGISTER, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> LinkOut:
    at = now(request)
    days = int(current(request, db).signup_link_days)
    token = secrets.token_urlsafe(32)
    row = SignupLink(
        token_hash=_hash(token),
        purpose=body.purpose,
        note=(body.note or "").strip() or None,
        created_by=session.user_id,
        created_at=at,
        expires_at=at + timedelta(days=days),
    )
    db.add(row)
    db.flush()
    record_event(
        db,
        category=Category.SECURITY,
        action="signup.link_created",
        actor_id=session.user_id,
        resource_type="signup_link",
        resource_id=row.id,
        occurred_at=at,
        after={"purpose": body.purpose, "days": days},
        context=_context(request),
    )
    return LinkOut(url=f"/inscription/{token}", expires_at=row.expires_at)


def _usable_link(db: Session, token: str, at: datetime) -> SignupLink:
    link = db.scalar(select(SignupLink).where(SignupLink.token_hash == _hash(token)))
    used = db.scalar(select(SignupUse.id).where(SignupUse.link_id == link.id)) if link else None
    if link is None or used is not None or at >= link.expires_at:
        raise HTTPException(status_code=404, detail=INVALID_LINK)
    return link


@router.get(
    "/signup/{token}",
    response_model=SignupView,
    dependencies=[PUBLIC, Depends(signup_rate_limit)],
)
def signup_view(request: Request, token: str, db: DB) -> SignupView:
    link = _usable_link(db, token, now(request))
    return SignupView(purpose=link.purpose, expires_at=link.expires_at)


@router.post(
    "/signup/{token}",
    response_model=SignedUp,
    status_code=201,
    dependencies=[PUBLIC, Depends(signup_rate_limit)],
)
def signup(request: Request, token: str, body: PersonIn, db: DB) -> SignedUp:
    at = now(request)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('jini.signup', 0))"))
    link = _usable_link(db, token, at)
    given, family, email = _clean_person(body)
    user, to_invite = _create_account(request, db, given, family, email, "pending", at)
    db.add(SignupUse(link_id=link.id, user_id=user.id, used_at=at))
    db.flush()
    record_event(
        db,
        category=Category.SECURITY,
        action="signup.used",
        actor_id=user.id,
        resource_type="user",
        resource_id=user.id,
        occurred_at=at,
        after={"link_id": link.id, "purpose": link.purpose},
        context=_context(request),
    )
    db.commit()
    # Le compte peut activer son second facteur ; il n'accède à Jini qu'après une décision.
    if to_invite:
        _invite(request, user, email)
    notify(
        db,
        request.app.state.mail_sender,
        {link.created_by},
        NotificationTitle.SIGNUP_PENDING,
        path=JiniPath("/decisions"),
    )
    return SignedUp(status="pending")


@router.get("/people/pending", response_model=PendingList)
def pending_people(
    session: Annotated[CurrentSession, requires(Permission.DECISIONS_RECORD)],
    db: DB,
) -> PendingList:
    rows = db.execute(
        select(User.id, PersonProfile.given_name, PersonProfile.family_name, User.created_at)
        .join(PersonProfile, PersonProfile.user_id == User.id)
        .where(User.status == "pending")
        .order_by(User.created_at)
    ).all()
    purposes = {
        uid: purpose
        for uid, purpose in db.execute(
            select(SignupUse.user_id, SignupLink.purpose).join(
                SignupLink, SignupLink.id == SignupUse.link_id
            )
        )
    }
    return PendingList(
        people=[
            PendingPerson(
                user_id=uid,
                name=f"{given} {family}",
                purpose=purposes.get(uid),
                signed_up_at=created,
            )
            for uid, given, family, created in rows
        ]
    )


@router.post("/people/employees", response_model=EmployeeOut, status_code=201)
def register_employee(
    request: Request,
    body: EmployeeIn,
    session: Annotated[
        CurrentSession, requires(Permission.EMPLOYEES_REGISTER, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> EmployeeOut:
    at = now(request)
    roles = roles_of(db, session.user_id, at)
    author = decision_policy.Person(session.user_id, roles.functions, roles.capacities)
    allowed = decision_policy.may_register_employee(author)
    if not allowed.allowed:
        raise _refused(403, "employee_register_refused", allowed.reason or "Refusé.")
    department = db.get(Department, body.department_id)
    if department is None or not department.active:
        raise _refused(422, "department_not_found", "Pôle introuvable.")
    given, family, email = _clean_person(body)
    user, to_invite = _create_account(request, db, given, family, email, "active", at)
    db.add(
        FunctionAssignment(
            user_id=user.id,
            function=Function.EMPLOYEE.value,
            department_id=department.id,
            started_at=at,
        )
    )
    db.flush()
    record_event(
        db,
        category=Category.SECURITY,
        action="employee.registered",
        actor_id=session.user_id,
        resource_type="user",
        resource_id=user.id,
        occurred_at=at,
        after={"department_id": department.id},
        context=_context(request),
    )
    db.commit()
    invited = _invite(request, user, email) if to_invite else False
    # Audit F3, ADR-0062 : chaque inscription faite par l'administrateur technique est connue du
    # Président et des fondateurs (mail sans nom) : un compte fantôme ne passe pas inaperçu.
    notify(
        db,
        request.app.state.mail_sender,
        overseers(db, at),
        NotificationTitle.EMPLOYEE_REGISTERED,
        path=JiniPath("/directory"),
    )
    return EmployeeOut(user_id=user.id, invited=invited)
