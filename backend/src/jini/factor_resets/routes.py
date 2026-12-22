"""Réinitialisation des facteurs d'une personne qui les a tous perdus (ADR-0014, ADR-0052, #70).

- `GET /api/factor-resets` : les demandes que l'on peut suivre (administrateur technique), ou
  celles où l'on est appelé à confirmer l'identité (Président, fondateurs).
- `GET /api/factor-resets/people` : les comptes actifs, pour ouvrir une demande.
- `POST /api/factor-resets` : l'administrateur technique ouvre une demande, avec un pourquoi.
- `POST /api/factor-resets/{id}/confirm` : identité vérifiée en face à face ou en visio.
- `POST /api/factor-resets/{id}/execute` : l'administrateur technique exécute, dans cet ordre :
  sessions de Jini fermées, sessions de Zitadel fermées, facteurs retirés et vérifiés, puis mail
  de récupération à la personne et mail à tous les fondateurs.

Qui fait quoi est décidé par `policies.factor_resets`. Chaque étape est tracée au journal de
sécurité, ancrée pour un rôle sensible ; toute action exige une authentification récente.
"""

import logging
import uuid
from datetime import datetime
from typing import Annotated

import httpx2 as httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.notify import notify
from jini.capital.service import holders
from jini.config import Settings
from jini.db.session import db_session
from jini.factor_resets.models import FactorReset, FactorResetConfirmation, FactorResetExecution
from jini.identity.models import User, UserSession
from jini.identity.permissions import Permission, requires, roles_of
from jini.identity.sessions import CurrentSession, audit_session, end_session, now
from jini.identity.zitadel_accounts import FactorResetter, ZitadelAccounts
from jini.identity.zitadel_config import ZitadelConfigError
from jini.integrity.anchoring import request_anchor
from jini.mail import FactorRecovery, IdentityUserId, JiniPath, MailSendError, NotificationTitle
from jini.organisation.models import PersonProfile
from jini.policies import factor_resets as policy

logger = logging.getLogger("jini.security")
router = APIRouter(tags=["factor-resets"])
DB = Annotated[Session, Depends(db_session, scope="function")]
PAGE = JiniPath("/reinitialisations")


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def resetter(request: Request) -> FactorResetter:
    """Client Zitadel de l'application (compte de service) ; faux client dans les tests."""
    state = request.app.state
    found = getattr(state, "factor_resetter", None)
    if found is None:
        settings: Settings = state.settings
        if settings.zitadel_service_token_file is None:
            raise _refused(503, "accounts_unavailable", "Comptes indisponibles pour l'instant.")
        found = ZitadelAccounts(settings)
        state.factor_resetter = found
    result: FactorResetter = found
    return result


def _member(db: Session, user_id: uuid.UUID, at: datetime) -> policy.Member:
    roles = roles_of(db, user_id, at)
    return policy.Member(user_id, frozenset(roles.functions), frozenset(roles.capacities))


def _organisation(db: Session, at: datetime, *extra: uuid.UUID) -> tuple[policy.Member, ...]:
    """Présidents et fondateurs en fonction, plus les personnes utiles au calcul."""
    role_holders = holders(db, at)
    ids = set(role_holders.presidents | role_holders.founders) | set(extra)
    return tuple(_member(db, i, at) for i in sorted(ids))


def _as_policy(db: Session, reset: FactorReset, at: datetime) -> policy.Reset:
    confirmed = frozenset(
        db.scalars(
            select(FactorResetConfirmation.confirmed_by).where(
                FactorResetConfirmation.reset_id == reset.id
            )
        )
    )
    executed = db.get(FactorResetExecution, reset.id) is not None
    return policy.Reset(
        person=_member(db, reset.person_id, at),
        opened_by=reset.opened_by,
        opened_at=reset.opened_at,
        confirmed_by=confirmed,
        executed=executed,
    )


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = db.execute(
        select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name).where(
            PersonProfile.user_id.in_(ids)
        )
    )
    return {user_id: f"{given} {family}" for user_id, given, family in rows}


class Confirmation(BaseModel):
    name: str
    method: str
    confirmed_at: datetime


class ResetOut(BaseModel):
    id: uuid.UUID
    person_id: uuid.UUID
    person_name: str
    reason: str
    opened_by_name: str
    opened_at: datetime
    expires_at: datetime
    status: policy.Status
    # Qui confirme : `president` ou `founders` (deux), d'après les rôles de la personne.
    confirmed_by_role: str
    needed: int
    confirmations: list[Confirmation]
    # Personne d'éligible pour confirmer : la demande est bloquée (§5.1).
    blocked_reason: str | None
    can_confirm: bool
    can_execute: bool
    executed_at: datetime | None
    recovery_sent: bool | None


def _out(
    db: Session, reset: FactorReset, me: policy.Member, at: datetime, executor: bool
) -> ResetOut:
    state = _as_policy(db, reset, at)
    organisation = _organisation(db, at, reset.person_id, reset.opened_by, me.id)
    eligible = policy.eligible_confirmers(state.person, reset.opened_by, organisation)
    rows = list(
        db.scalars(
            select(FactorResetConfirmation)
            .where(FactorResetConfirmation.reset_id == reset.id)
            .order_by(FactorResetConfirmation.confirmed_at)
        )
    )
    execution = db.get(FactorResetExecution, reset.id)
    names = _names(db, {reset.person_id, reset.opened_by, *(r.confirmed_by for r in rows)})
    return ResetOut(
        id=reset.id,
        person_id=reset.person_id,
        person_name=names.get(reset.person_id, ""),
        reason=reset.reason,
        opened_by_name=names.get(reset.opened_by, ""),
        opened_at=reset.opened_at,
        expires_at=reset.opened_at + policy.VALIDITY,
        status=policy.status(state, organisation, at),
        confirmed_by_role="founders" if policy.by_founders(state.person) else "president",
        needed=policy.needed(state.person),
        confirmations=[
            Confirmation(
                name=names.get(r.confirmed_by, ""), method=r.method, confirmed_at=r.confirmed_at
            )
            for r in rows
        ],
        blocked_reason=None if eligible.allowed else eligible.reason,
        can_confirm=policy.may_confirm(me.id, state, organisation, at).allowed,
        can_execute=executor and policy.may_execute(me, state, organisation, at).allowed,
        executed_at=execution.executed_at if execution else None,
        recovery_sent=execution.recovery_sent if execution else None,
    )


def _visible(db: Session, reset: FactorReset, me: policy.Member, at: datetime) -> bool:
    """L'administrateur technique suit toutes les demandes ; les autres, celles où ils sont
    appelés à confirmer ou ont confirmé. Jamais la personne concernée (contrôle de périmètre)."""
    if me.id == reset.person_id:
        return False
    if me.tech_admin:
        return True
    organisation = _organisation(db, at, reset.person_id, reset.opened_by, me.id)
    person = _member(db, reset.person_id, at)
    eligible = policy.eligible_confirmers(person, reset.opened_by, organisation).eligible
    confirmed = db.get(FactorResetConfirmation, (reset.id, me.id)) is not None
    return me.id in eligible or confirmed


def pending_for(db: Session, me: uuid.UUID, at: datetime) -> list[tuple[uuid.UUID, datetime]]:
    """Demandes où j'ai à confirmer l'identité (« À faire pour moi ») : id et échéance."""
    recent = db.scalars(
        select(FactorReset).where(FactorReset.opened_at > at - policy.VALIDITY)
    ).all()
    pending = []
    for reset in recent:
        if reset.person_id == me:
            continue
        organisation = _organisation(db, at, reset.person_id, reset.opened_by, me)
        if policy.may_confirm(me, _as_policy(db, reset, at), organisation, at).allowed:
            pending.append((reset.id, reset.opened_at + policy.VALIDITY))
    return pending


class ResetsOut(BaseModel):
    resets: list[ResetOut]
    # Qui peut ouvrir une demande : l'administrateur technique (`policies.factor_resets`).
    can_open: bool


@router.get("/factor-resets", response_model=ResetsOut)
def list_resets(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.FACTOR_RESETS_USE)],
    db: DB,
) -> ResetsOut:
    at = now(request)
    me = _member(db, session.user_id, at)
    resets = db.scalars(select(FactorReset).order_by(FactorReset.opened_at.desc()).limit(100))
    return ResetsOut(
        resets=[_out(db, r, me, at, me.tech_admin) for r in resets if _visible(db, r, me, at)],
        can_open=me.tech_admin,
    )


class PersonOut(BaseModel):
    id: uuid.UUID
    name: str


class PeopleOut(BaseModel):
    people: list[PersonOut]


@router.get("/factor-resets/people", response_model=PeopleOut)
def people(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.FACTOR_RESETS_USE)],
    db: DB,
) -> PeopleOut:
    """Comptes actifs, sauf soi-même : seulement pour qui peut ouvrir une demande."""
    me = _member(db, session.user_id, now(request))
    if not me.tech_admin:
        raise _refused(403, "factor_reset_refused", "Action non autorisée.")
    rows = db.execute(
        select(User.id, PersonProfile.given_name, PersonProfile.family_name)
        .join(PersonProfile, PersonProfile.user_id == User.id)
        .where(User.status == "active", User.id != session.user_id)
        .order_by(PersonProfile.family_name, PersonProfile.given_name)
    )
    return PeopleOut(
        people=[PersonOut(id=i, name=f"{given} {family}") for i, given, family in rows]
    )


class OpenIn(BaseModel):
    person_id: uuid.UUID
    reason: str = Field(max_length=500)

    @field_validator("reason")
    @classmethod
    def _why(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("pourquoi trop court")
        return value


def _anchor_if_sensitive(db: Session, person: policy.Member, event: str, at: datetime) -> None:
    if person.sensitive:
        request_anchor(db, event, at)


@router.post("/factor-resets", response_model=ResetOut, status_code=201)
def open_reset(
    request: Request,
    body: OpenIn,
    session: Annotated[
        CurrentSession, requires(Permission.FACTOR_RESETS_USE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ResetOut:
    at = now(request)
    person_user = db.get(User, body.person_id)
    if person_user is None or person_user.status != "active":
        raise _refused(404, "person_not_found", "Introuvable.")
    me = _member(db, session.user_id, at)
    person = _member(db, body.person_id, at)
    decision = policy.may_open(me, person)
    if not decision.allowed:
        raise _refused(403, "factor_reset_refused", "Action non autorisée.")
    _lock(db, f"jini.factor_reset.person:{person.id}")
    organisation = _organisation(db, at, person.id, me.id)
    confirmers = policy.eligible_confirmers(person, me.id, organisation)
    if not confirmers.allowed:
        logger.warning("Réinitialisation bloquée : personne d'éligible pour confirmer")
        raise _refused(409, "factor_reset_blocked", confirmers.reason or "Bloqué.")
    for other in db.scalars(select(FactorReset).where(FactorReset.person_id == person.id)):
        if policy.status(_as_policy(db, other, at), organisation, at) in (
            policy.Status.WAITING,
            policy.Status.READY,
        ):
            raise _refused(409, "factor_reset_open", "Une demande est déjà en cours.")
    reset = FactorReset(person_id=person.id, reason=body.reason, opened_by=me.id, opened_at=at)
    db.add(reset)
    db.flush()
    record_event(
        db,
        category=Category.SECURITY,
        action="factor_reset.opened",
        actor_id=me.id,
        resource_type="factor_reset",
        resource_id=reset.id,
        occurred_at=at,
        after={"person_id": person.id},
        rationale=body.reason,
        context=_context(request),
    )
    _anchor_if_sensitive(db, person, "factor_reset.opened", at)
    db.commit()
    notify(
        db,
        request.app.state.mail_sender,
        confirmers.eligible,
        NotificationTitle.FACTOR_RESET_TO_CONFIRM,
        path=PAGE,
    )
    return _out(db, reset, me, at, executor=True)


def _lock(db: Session, key: str) -> None:
    """Verrou de transaction : les tables sont en ajout seul, sans `FOR UPDATE` possible."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})


def _locked(db: Session, reset_id: uuid.UUID) -> FactorReset:
    _lock(db, f"jini.factor_reset:{reset_id}")
    reset = db.get(FactorReset, reset_id)
    if reset is None:
        raise _refused(404, "factor_reset_not_found", "Introuvable.")
    return reset


class ConfirmIn(BaseModel):
    method: policy.Check


@router.post("/factor-resets/{reset_id}/confirm", response_model=ResetOut)
def confirm_reset(
    request: Request,
    reset_id: uuid.UUID,
    body: ConfirmIn,
    session: Annotated[
        CurrentSession, requires(Permission.FACTOR_RESETS_USE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ResetOut:
    at = now(request)
    reset = _locked(db, reset_id)
    me = _member(db, session.user_id, at)
    if not _visible(db, reset, me, at):
        raise _refused(404, "factor_reset_not_found", "Introuvable.")
    state = _as_policy(db, reset, at)
    organisation = _organisation(db, at, reset.person_id, reset.opened_by, me.id)
    if not policy.may_confirm(me.id, state, organisation, at).allowed:
        raise _refused(409, "factor_reset_refused", "Vous ne pouvez pas confirmer cette demande.")
    db.add(
        FactorResetConfirmation(
            reset_id=reset.id, confirmed_by=me.id, method=body.method.value, confirmed_at=at
        )
    )
    record_event(
        db,
        category=Category.SECURITY,
        action="factor_reset.confirmed",
        actor_id=me.id,
        resource_type="factor_reset",
        resource_id=reset.id,
        occurred_at=at,
        after={"method": body.method.value},
        context=_context(request),
    )
    _anchor_if_sensitive(db, state.person, "factor_reset.confirmed", at)
    db.commit()
    return _out(db, reset, me, at, me.tech_admin)


def _end_jini_sessions(db: Session, person_id: uuid.UUID, at: datetime, actor: uuid.UUID) -> int:
    open_sessions = list(
        db.scalars(
            select(UserSession)
            .where(UserSession.user_id == person_id, UserSession.ended_at.is_(None))
            .with_for_update()
        )
    )
    for row in open_sessions:
        end_session(row, at, "revoked")
        audit_session(
            db,
            "session.revoked",
            row,
            actor_id=actor,
            instant=at,
            before={"status": "open"},
            after={"status": "ended", "reason": "factor_reset"},
        )
    return len(open_sessions)


@router.post("/factor-resets/{reset_id}/execute", response_model=ResetOut)
def execute_reset(
    request: Request,
    reset_id: uuid.UUID,
    session: Annotated[
        CurrentSession, requires(Permission.FACTOR_RESETS_USE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ResetOut:
    at = now(request)
    reset = _locked(db, reset_id)
    me = _member(db, session.user_id, at)
    if not _visible(db, reset, me, at):
        raise _refused(404, "factor_reset_not_found", "Introuvable.")
    state = _as_policy(db, reset, at)
    organisation = _organisation(db, at, reset.person_id, reset.opened_by, me.id)
    if not policy.may_execute(me, state, organisation, at).allowed:
        raise _refused(409, "factor_reset_refused", "Cette demande ne peut pas être exécutée.")
    person_user = db.get(User, reset.person_id)
    if person_user is None:
        raise _refused(404, "factor_reset_not_found", "Introuvable.")
    # 1. Toutes les sessions de Jini d'abord, gardées fermées même si Zitadel échoue ensuite.
    jini_sessions = _end_jini_sessions(db, reset.person_id, at, me.id)
    db.commit()
    reset = _locked(db, reset_id)
    accounts = resetter(request)
    # 2. Sessions de Zitadel, puis facteurs retirés et vérifiés.
    try:
        zitadel_sessions = accounts.end_sessions(person_user.idp_subject)
        removed = accounts.remove_factors(person_user.idp_subject)
    except (ZitadelConfigError, httpx.HTTPError, OSError) as exc:
        logger.warning("Réinitialisation non faite dans Zitadel : %s", type(exc).__name__)
        raise _refused(502, "accounts_unavailable", "Réinitialisation impossible.") from exc
    # 3. Mail à la personne : de quoi choisir un nouveau mot de passe.
    recovery_sent = False
    email = db.scalar(select(PersonProfile.email).where(PersonProfile.user_id == reset.person_id))
    if email:
        try:
            code = accounts.recovery_code(person_user.idp_subject)
            request.app.state.mail_sender.send(
                (email,), FactorRecovery(IdentityUserId(person_user.idp_subject), code)
            )
            recovery_sent = True
        except (ZitadelConfigError, MailSendError, ValueError, httpx.HTTPError) as exc:
            logger.warning("Mail de récupération non envoyé : %s", type(exc).__name__)
    db.add(
        FactorResetExecution(
            reset_id=reset.id,
            executed_by=me.id,
            executed_at=at,
            sessions_ended=jini_sessions + zitadel_sessions,
            factors_removed=removed,
            recovery_sent=recovery_sent,
        )
    )
    record_event(
        db,
        category=Category.SECURITY,
        action="factor_reset.executed",
        actor_id=me.id,
        resource_type="factor_reset",
        resource_id=reset.id,
        occurred_at=at,
        after={
            "person_id": reset.person_id,
            "sessions_ended": jini_sessions + zitadel_sessions,
            "factors_removed": removed,
            "recovery_sent": int(recovery_sent),
        },
        context=_context(request),
    )
    _anchor_if_sensitive(db, state.person, "factor_reset.executed", at)
    db.commit()
    # 4. Tous les fondateurs sont prévenus, sans le nom de la personne.
    notify(
        db,
        request.app.state.mail_sender,
        holders(db, at).founders,
        NotificationTitle.FACTOR_RESET_DONE,
        path=PAGE,
    )
    return _out(db, reset, me, at, executor=True)
