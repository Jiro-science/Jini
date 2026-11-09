"""Sessions de navigateur (BFF) : cookie opaque, empreinte en base, CSRF, expirations.

- Le cookie `__Host-jini_session` porte un jeton aléatoire ; la base ne garde que son empreinte
  SHA-256 (une fuite de la table ne donne aucune session utilisable).
- Expiration après 30 minutes d'inactivité et 12 heures après la connexion (réglages) ; une
  session expirée ou fermée est marquée « terminée » et ne rouvre jamais.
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

from jini.config import Settings
from jini.db.session import session_bd
from jini.identity.models import FinDeSession, User, UserSession
from jini.identity.oidc import IdentiteVerifiee

journal = logging.getLogger("jini.securite")

COOKIE_SESSION = "__Host-jini_session"
ENTETE_CSRF = "x-csrf-token"
AUTHENTIFICATION_REQUISE = "Authentification requise."


def empreinte(jeton: str) -> bytes:
    return hashlib.sha256(jeton.encode()).digest()


def maintenant(requete: Request) -> datetime:
    instant: datetime = requete.app.state.horloge()
    return instant


@dataclass(frozen=True)
class SessionCourante:
    id: uuid.UUID
    user_id: uuid.UUID
    csrf_token: str
    created_at: datetime
    expires_at: datetime
    previous_login_at: datetime | None


def ouvrir_session(
    db: Session,
    *,
    compte: User,
    identite: IdentiteVerifiee,
    instant: datetime,
    settings: Settings,
    ip: str | None,
    agent: str | None,
) -> str:
    """Crée la session et renvoie le jeton du cookie (jamais stocké en clair)."""
    jeton = secrets.token_urlsafe(32)
    db.add(
        UserSession(
            token_hash=empreinte(jeton),
            csrf_token=secrets.token_urlsafe(32),
            user_id=compte.id,
            auth_time=identite.auth_time,
            amr=identite.amr,
            id_token=identite.id_token,
            previous_login_at=compte.last_login_at,
            ip_address=ip,
            user_agent=(agent or "")[:255] or None,
            created_at=instant,
            last_seen_at=instant,
            expires_at=instant + timedelta(hours=settings.session_duree_max_heures),
        )
    )
    compte.last_login_at = instant
    return jeton


def terminer(session: UserSession, instant: datetime, raison: FinDeSession) -> None:
    """Session terminée : elle ne rouvre jamais, et l'ID token est effacé."""
    session.ended_at = instant
    session.end_reason = raison
    session.id_token = None


def session_courante(
    requete: Request, db: Annotated[Session, Depends(session_bd)]
) -> SessionCourante:
    """Dépendance : la session valide du navigateur, sinon 401 (message générique)."""
    jeton = requete.cookies.get(COOKIE_SESSION)
    if not jeton:
        raise HTTPException(status_code=401, detail=AUTHENTIFICATION_REQUISE)
    ligne = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == empreinte(jeton))
        .with_for_update(of=UserSession)
    ).one_or_none()
    if ligne is None:
        raise HTTPException(status_code=401, detail=AUTHENTIFICATION_REQUISE)
    session, compte = ligne
    if session.ended_at is not None:
        raise HTTPException(status_code=401, detail=AUTHENTIFICATION_REQUISE)
    settings: Settings = requete.app.state.settings
    instant = maintenant(requete)
    inactivite = timedelta(minutes=settings.session_inactivite_minutes)
    if instant >= session.expires_at or instant - session.last_seen_at > inactivite:
        terminer(session, instant, "expired")
        db.commit()
        raise HTTPException(status_code=401, detail=AUTHENTIFICATION_REQUISE)
    if compte.status != "active":
        terminer(session, instant, "revoked")
        db.commit()
        journal.warning("Session refusée : compte désactivé")
        raise HTTPException(status_code=401, detail=AUTHENTIFICATION_REQUISE)
    session.last_seen_at = instant
    return SessionCourante(
        id=session.id,
        user_id=session.user_id,
        csrf_token=session.csrf_token,
        created_at=session.created_at,
        expires_at=session.expires_at,
        previous_login_at=session.previous_login_at,
    )


def exiger_csrf(
    requete: Request, session: Annotated[SessionCourante, Depends(session_courante)]
) -> SessionCourante:
    """Dépendance des routes modifiantes : le jeton CSRF de la session doit accompagner la
    requête. Un autre site ne peut pas le lire (CORS fermé), donc pas le joindre."""
    recu = requete.headers.get(ENTETE_CSRF, "")
    if not hmac.compare_digest(recu.encode(), session.csrf_token.encode()):
        journal.warning("Requête refusée : jeton CSRF absent ou invalide")
        raise HTTPException(status_code=403, detail="Requête refusée.")
    return session


SessionValide = Annotated[SessionCourante, Depends(session_courante)]
SessionAvecCsrf = Annotated[SessionCourante, Depends(exiger_csrf)]
