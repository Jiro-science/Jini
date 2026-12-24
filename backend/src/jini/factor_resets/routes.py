"""Déblocage d'une personne qui a perdu tous ses facteurs (ADR-0014, ADR-0052, #70).

Décision du porteur (22/12/2026) : le Président ou un fondateur débloque la personne **en une
fois**, après avoir vérifié son identité en face à face ou en visio ; jamais soi-même.

- `GET /api/factor-resets` : les déblocages faits, et les personnes que l'on peut débloquer.
- `POST /api/factor-resets` : débloquer, dans cet ordre : sessions de Jini fermées, sessions de
  Zitadel fermées, facteurs retirés et vérifiés, ancien mot de passe rendu inutilisable, puis
  mail de récupération à la personne et mail à tous les fondateurs.

Qui débloque est décidé par `policies.factor_resets`. Tracé au journal de sécurité, ancré pour
un rôle sensible ; authentification récente et CSRF exigés.
"""

import logging
import uuid
from datetime import datetime, timedelta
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
from jini.messaging import push
from jini.organisation.models import PersonProfile
from jini.policies import factor_resets as policy

logger = logging.getLogger("jini.security")
router = APIRouter(tags=["factor-resets"])
DB = Annotated[Session, Depends(db_session, scope="function")]
PAGE = JiniPath("/reinitialisations")
# Un déblocage à l'instant pour la même personne : le second s'arrête (audit F2).
RECENT = timedelta(minutes=5)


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


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = db.execute(
        select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name).where(
            PersonProfile.user_id.in_(ids)
        )
    )
    return {user_id: f"{given} {family}" for user_id, given, family in rows}


class ResetOut(BaseModel):
    id: uuid.UUID
    person_name: str
    reason: str
    method: str
    done_by_name: str
    done_at: datetime
    # Le mail de récupération est parti (sinon, renvoyer un lien depuis la console de Zitadel).
    recovery_sent: bool


class PersonOut(BaseModel):
    id: uuid.UUID
    name: str


class ResetsOut(BaseModel):
    resets: list[ResetOut]
    # Personnes que je peux débloquer (vide si je ne débloque pas).
    people: list[PersonOut]


def _outs(db: Session, rows: list[FactorReset]) -> list[ResetOut]:
    ids = [r.id for r in rows]
    checks = {
        c.reset_id: c.method
        for c in db.scalars(
            select(FactorResetConfirmation).where(FactorResetConfirmation.reset_id.in_(ids))
        )
    }
    done = {
        e.reset_id: e
        for e in db.scalars(
            select(FactorResetExecution).where(FactorResetExecution.reset_id.in_(ids))
        )
    }
    names = _names(db, {r.person_id for r in rows} | {r.opened_by for r in rows})
    return [
        ResetOut(
            id=r.id,
            person_name=names.get(r.person_id, ""),
            reason=r.reason,
            method=checks.get(r.id, ""),
            done_by_name=names.get(r.opened_by, ""),
            done_at=r.opened_at,
            recovery_sent=done[r.id].recovery_sent,
        )
        for r in rows
        if r.id in done
    ]


@router.get("/factor-resets", response_model=ResetsOut)
def list_resets(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.FACTOR_RESETS_USE)],
    db: DB,
) -> ResetsOut:
    """L'historique des déblocages (Président et fondateurs), et qui je peux débloquer."""
    at = now(request)
    me = _member(db, session.user_id, at)
    if not me.unlocks:
        return ResetsOut(resets=[], people=[])
    rows = list(db.scalars(select(FactorReset).order_by(FactorReset.opened_at.desc()).limit(100)))
    people = db.execute(
        select(User.id, PersonProfile.given_name, PersonProfile.family_name)
        .join(PersonProfile, PersonProfile.user_id == User.id)
        .where(User.status == "active", User.id != session.user_id)
        .order_by(PersonProfile.family_name, PersonProfile.given_name)
    )
    return ResetsOut(
        resets=_outs(db, rows),
        people=[PersonOut(id=i, name=f"{given} {family}") for i, given, family in people],
    )


class ResetIn(BaseModel):
    person_id: uuid.UUID
    reason: str = Field(max_length=500)
    method: policy.Check

    @field_validator("reason")
    @classmethod
    def _why(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("pourquoi trop court")
        return value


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
    # Un téléphone volé ne reçoit plus le début des messages.
    push.silence(db, person_id, at)
    return len(open_sessions)


@router.post("/factor-resets", response_model=ResetOut, status_code=201)
def reset_factors(
    request: Request,
    body: ResetIn,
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
    if not policy.may_reset(me, person).allowed:
        raise _refused(403, "factor_reset_refused", "Action non autorisée.")
    # Un seul déblocage à la fois pour une personne (tables en ajout seul, sans FOR UPDATE).
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.factor_reset.person:{person.id}"},
    )
    # Le verrou reste tenu jusqu'à la fin (une seule transaction) : un second déblocage lancé en
    # même temps attend, puis voit celui-ci et s'arrête (audit F2).
    recent = db.scalar(
        select(FactorResetExecution.reset_id)
        .join(FactorReset, FactorReset.id == FactorResetExecution.reset_id)
        .where(FactorReset.person_id == person.id, FactorResetExecution.executed_at >= at - RECENT)
    )
    if recent is not None:
        raise _refused(409, "factor_reset_recent", "Cette personne vient d'être débloquée.")
    # 1. Toutes les sessions de Jini d'abord.
    jini_sessions = _end_jini_sessions(db, person.id, at, me.id)
    accounts = resetter(request)
    # 2. Sessions de Zitadel, facteurs retirés et vérifiés, ancien mot de passe inutilisable.
    try:
        zitadel_sessions = accounts.end_sessions(person_user.idp_subject)
        removed = accounts.remove_factors(person_user.idp_subject)
        # L'ancien mot de passe ne sert plus (audit E3) : seul le lien du mail en donne un.
        accounts.lock_password(person_user.idp_subject)
    except (ZitadelConfigError, httpx.HTTPError, OSError) as exc:
        logger.warning("Déblocage non fait dans Zitadel : %s", type(exc).__name__)
        # Les sessions de Jini restent fermées, même si Zitadel a échoué.
        db.commit()
        raise _refused(502, "accounts_unavailable", "Déblocage impossible.") from exc
    # 3. Mail à la personne : de quoi choisir un nouveau mot de passe.
    recovery_sent = False
    email = db.scalar(select(PersonProfile.email).where(PersonProfile.user_id == person.id))
    if email:
        try:
            code = accounts.recovery_code(person_user.idp_subject)
            request.app.state.mail_sender.send(
                (email,), FactorRecovery(IdentityUserId(person_user.idp_subject), code)
            )
            recovery_sent = True
        except (ZitadelConfigError, MailSendError, ValueError, httpx.HTTPError) as exc:
            logger.warning("Mail de récupération non envoyé : %s", type(exc).__name__)
    reset = FactorReset(person_id=person.id, reason=body.reason, opened_by=me.id, opened_at=at)
    db.add(reset)
    db.flush()
    db.add(
        FactorResetConfirmation(
            reset_id=reset.id, confirmed_by=me.id, method=body.method.value, confirmed_at=at
        )
    )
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
            "person_id": person.id,
            "method": body.method.value,
            "sessions_ended": jini_sessions + zitadel_sessions,
            "factors_removed": removed,
            "recovery_sent": recovery_sent,
        },
        rationale=body.reason,
        context=_context(request),
    )
    if person.sensitive:
        request_anchor(db, "factor_reset.executed", at)
    db.commit()
    # 4. Tous les fondateurs sont prévenus, sans le nom de la personne.
    notify(
        db,
        request.app.state.mail_sender,
        holders(db, at).founders,
        NotificationTitle.FACTOR_RESET_DONE,
        path=PAGE,
    )
    return _outs(db, [reset])[0]
