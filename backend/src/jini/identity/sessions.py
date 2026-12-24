"""Sessions de navigateur (BFF) : cookie opaque, hash_token en base, CSRF, expirations.

- Le cookie `__Host-jini_session` porte un jeton aléatoire ; la base ne garde que son empreinte
  SHA-256 (une fuite de la table ne donne aucune session utilisable).
- Expiration après une inactivité (2 heures pour un rôle sensible, 8 heures sinon) et 12 heures
  après la connexion (réglages, ADR-0062) ; une session expirée ou fermée est marquée
  « terminée » et ne rouvre jamais.
- Toute requête modifiante d'une session exige l'en-tête X-CSRF-Token (jeton propre à la
  session), en plus du contrôle d'origine du socle HTTP.
"""

import hashlib
import hmac
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.config import Settings
from jini.db.session import db_session
from jini.identity.models import SessionEndReason, User, UserSession
from jini.identity.oidc import VerifiedIdentity

logger = logging.getLogger("jini.security")

COOKIE_SESSION = "__Host-jini_session"
CSRF_HEADER = "x-csrf-token"
# Requête faite par la page toute seule (nouveau message reçu) : elle ne prolonge pas la session,
# sinon une conversation active empêcherait la déconnexion après inactivité.
PASSIVE_HEADER = "x-jini-passive"
PASSIVE_PATHS = ("/api/messaging/stream", "/api/messaging/attachments/")
AUTHENTICATION_REQUIRED = "Authentification requise."
# Une lecture ne note l'activité que si la dernière trace est plus vieille : une session peut finir
# trente secondes plus tôt, jamais plus tard.
ACTIVITY_STEP = timedelta(seconds=30)
READING = frozenset({"GET", "HEAD"})


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def now(request: Request) -> datetime:
    instant: datetime = request.app.state.clock()
    return instant


def idle_limit(db: Session, user_id: uuid.UUID, at: datetime, settings: Settings) -> timedelta:
    """Inactivité permise, relue à chaque fois : un rôle sensible reçu en cours de session
    raccourcit celle-ci aussitôt."""
    # Import tardif : les droits se fondent sur la session.
    from jini.identity.permissions import holds_sensitive_role

    minutes = settings.session_idle_minutes
    if holds_sensitive_role(db, user_id, at):
        minutes = min(minutes, settings.session_sensitive_idle_minutes)
    return timedelta(minutes=minutes)


def closes_at(
    db: Session, session: UserSession, at: datetime, settings: Settings, *, exact: bool = True
) -> datetime:
    """Quand cette session se fermera si plus rien ne se passe. Sans `exact`, les rôles ne sont lus
    que si la réponse en dépend : chaque demande passe par ici."""
    shortest = timedelta(
        minutes=min(settings.session_idle_minutes, settings.session_sensitive_idle_minutes)
    )
    if not exact and at - session.last_seen_at <= shortest:
        return min(session.expires_at, session.last_seen_at + shortest)
    limit = idle_limit(db, session.user_id, at, settings)
    return min(session.expires_at, session.last_seen_at + limit)


@dataclass(frozen=True)
class CurrentSession:
    id: uuid.UUID
    user_id: uuid.UUID
    csrf_token: str
    created_at: datetime
    expires_at: datetime
    previous_login_at: datetime | None
    # Dernière authentification chez Zitadel et méthodes employées (ID token, ADR-0019).
    auth_time: datetime | None
    amr: tuple[str, ...]
    # Passkeys enregistrées dans Zitadel ; None si inconnu (ADR-0023).
    passkey_count: int | None


def open_session(
    db: Session,
    *,
    user: User,
    identity: VerifiedIdentity,
    instant: datetime,
    settings: Settings,
    ip: str | None,
    user_agent: str | None,
    passkey_count: int | None,
) -> str:
    """Crée la session et renvoie le jeton du cookie (jamais stocké en clair). L'ouverture est
    inscrite au journal d'audit chaîné, avec l'adresse IP et l'appareil hors de la chaîne."""
    token = secrets.token_urlsafe(32)
    session = UserSession(
        token_hash=hash_token(token),
        csrf_token=secrets.token_urlsafe(32),
        user_id=user.id,
        auth_time=identity.auth_time,
        amr=identity.amr,
        passkey_count=passkey_count,
        id_token=identity.id_token,
        previous_login_at=user.last_login_at,
        ip_address=ip,
        user_agent=(user_agent or "")[:255] or None,
        created_at=instant,
        last_seen_at=instant,
        expires_at=instant + timedelta(hours=settings.session_max_hours),
    )
    db.add(session)
    db.flush()
    audit_session(
        db,
        "session.opened",
        session,
        actor_id=user.id,
        instant=instant,
        after={"status": "open"},
        context=Context(ip_address=ip, user_agent=user_agent),
    )
    user.last_login_at = instant
    return token


def audit_session(
    db: Session,
    action: str,
    session: UserSession,
    *,
    actor_id: uuid.UUID | None,
    instant: datetime,
    before: dict[str, str | int | None] | None = None,
    after: dict[str, str | int | None] | None = None,
    context: Context | None = None,
) -> None:
    """Événement de sécurité sur une session (que des identifiants dans la chaîne, D48)."""
    record_event(
        db,
        category=Category.SECURITY,
        action=action,
        actor_id=actor_id,
        resource_type="session",
        resource_id=session.id,
        occurred_at=instant,
        before=before,
        after=after,
        context=context,
    )


def end_session(session: UserSession, instant: datetime, reason: SessionEndReason) -> None:
    """Session terminée : elle ne rouvre jamais, et l'ID token est effacé."""
    session.ended_at = instant
    session.end_reason = reason
    session.id_token = None


def _open_row(db: Session, token: str, *, lock: bool) -> tuple[UserSession, User]:
    query = (
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == hash_token(token))
    )
    if lock:
        query = query.with_for_update(of=UserSession).execution_options(populate_existing=True)
    row = db.execute(query).one_or_none()
    if row is None or row[0].ended_at is not None:
        raise HTTPException(status_code=401, detail=AUTHENTICATION_REQUIRED)
    return row[0], row[1]


def current_session(
    request: Request, db: Annotated[Session, Depends(db_session, scope="function")]
) -> CurrentSession:
    """Dépendance : la session valide du navigateur, sinon 401 (message générique)."""
    token = request.cookies.get(COOKIE_SESSION)
    if not token:
        raise HTTPException(status_code=401, detail=AUTHENTICATION_REQUIRED)
    # Les écritures d'une même session passent une par une (double clic) ; les lectures se font
    # ensemble, sinon une seule personne occuperait toutes les places du serveur.
    reading = request.method in READING
    session, user = _open_row(db, token, lock=not reading)
    settings: Settings = request.app.state.settings
    instant = now(request)

    def expired() -> bool:
        if instant >= session.expires_at:
            return True
        return instant > closes_at(db, session, instant, settings, exact=False)

    if reading and (expired() or user.status != "active"):
        # Fin de session : relue sous verrou, pour ne la clore et ne la noter qu'une fois.
        session, user = _open_row(db, token, lock=True)
    if expired():
        end_session(session, instant, "expired")
        db.commit()
        raise HTTPException(status_code=401, detail=AUTHENTICATION_REQUIRED)
    if user.status != "active":
        end_session(session, instant, "revoked")
        audit_session(
            db,
            "session.revoked",
            session,
            actor_id=None,
            instant=instant,
            before={"status": "open"},
            after={"status": "ended", "reason": "user_disabled"},
        )
        db.commit()
        logger.warning("Session refusée : compte désactivé")
        raise HTTPException(status_code=401, detail=AUTHENTICATION_REQUIRED)
    passive = request.headers.get(PASSIVE_HEADER) or request.url.path.startswith(PASSIVE_PATHS)
    if not passive and (not reading or instant - session.last_seen_at >= ACTIVITY_STEP):
        session.last_seen_at = instant
    return CurrentSession(
        id=session.id,
        user_id=session.user_id,
        csrf_token=session.csrf_token,
        created_at=session.created_at,
        expires_at=session.expires_at,
        previous_login_at=session.previous_login_at,
        auth_time=session.auth_time,
        amr=tuple(session.amr),
        passkey_count=session.passkey_count,
    )


def require_csrf(
    request: Request, session: Annotated[CurrentSession, Depends(current_session)]
) -> CurrentSession:
    """Dépendance des routes modifiantes : le jeton CSRF de la session doit accompagner la
    requête. Un autre site ne peut pas le lire (CORS fermé), donc pas le joindre."""
    received = request.headers.get(CSRF_HEADER, "")
    if not hmac.compare_digest(received.encode(), session.csrf_token.encode()):
        logger.warning("Requête refusée : jeton CSRF absent ou invalide")
        raise HTTPException(status_code=403, detail="Requête refusée.")
    return session
