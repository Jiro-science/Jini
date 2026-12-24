"""Routes de connexion (BFF) et page « Mon compte ».

Parcours : /api/auth/login (départ vers Zitadel) → page de connexion de Zitadel →
/api/auth/callback (retour, ouverture de la session) → / (l'accueil, porteur 21/12/2026).
Tout échec renvoie vers /sign-in?error=1, sans détail : la raison exacte ne va que dans les
journaux.
"""

import hmac
import logging
import secrets
import uuid
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Context
from jini.bootstrap.status import review_pending_for
from jini.config import Settings
from jini.db.session import db_session
from jini.http.rate_limit import RateLimit
from jini.identity.models import LoginRequest, User, UserSession
from jini.identity.oidc import (
    OidcError,
    OidcProvider,
    callback_url,
    post_logout_url,
)
from jini.identity.passkeys import read_passkey_count, setup_url
from jini.identity.permissions import (
    PUBLIC,
    Permission,
    effective_permissions,
    passkey_missing,
    requires,
    roles_of,
    second_passkey_missing,
)
from jini.identity.sessions import (
    COOKIE_SESSION,
    CurrentSession,
    audit_session,
    closes_at,
    current_session,
    end_session,
    now,
    open_session,
)
from jini.organisation.models import PersonProfile
from jini.organisation.photos import current_photos
from jini.payroll.status import employed

logger = logging.getLogger("jini.security")

router = APIRouter(tags=["identity"])
DB = Annotated[Session, Depends(db_session, scope="function")]

LOGIN_COOKIE = "__Host-jini_login"
LOGIN_REQUEST_LIFETIME = timedelta(minutes=10)
# Après la connexion, on arrive sur l'accueil (porteur, 21/12/2026).
HOME_PAGE = "/"
FAILURE_PAGE = "/sign-in?error=1"


# Relevé des passkeys et lien d'ajout : chaque appel interroge Zitadel.
MAX_PASSKEY_CHECKS, PASSKEY_WINDOW_SECONDS = 10, 60


def _limiter(request: Request, name: str, maximum: int, window: int) -> RateLimit:
    """Limiteur propre à chaque application (ses compteurs ne sont pas partagés)."""
    state = request.app.state
    limit: RateLimit | None = getattr(state, name, None)
    if limit is None:
        limit = RateLimit(maximum, window)
        setattr(state, name, limit)
    return limit


async def login_rate_limit(request: Request) -> None:
    """Par adresse, réglable. Les essais de mot de passe, eux, sont freinés par Zitadel."""
    maximum = _app_settings(request).login_calls_per_minute
    await _limiter(request, "login_rate_limit", maximum, 60)(request)


async def passkey_rate_limit(
    request: Request, session: Annotated[CurrentSession, Depends(current_session)]
) -> None:
    """Par personne : tout un bureau partage la même adresse."""
    limit = _limiter(request, "passkey_rate_limit", MAX_PASSKEY_CHECKS, PASSKEY_WINDOW_SECONDS)
    limit.hit(str(session.user_id))


def _provider(request: Request) -> OidcProvider:
    provider: OidcProvider = request.app.state.oidc_provider
    return provider


def _app_settings(request: Request) -> Settings:
    app_settings: Settings = request.app.state.settings
    return app_settings


def _callback_url(request: Request) -> str:
    return callback_url(_app_settings(request).app_url)


def _set_cookie(response: Response, name: str, value: str, duration: timedelta) -> None:
    response.set_cookie(
        name,
        value,
        max_age=int(duration.total_seconds()),
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def _delete_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, path="/", secure=True, httponly=True, samesite="lax")


def _failure(reason: str) -> RedirectResponse:
    logger.warning("Connexion refusée : %s", reason)
    response = RedirectResponse(FAILURE_PAGE, status_code=302)
    _delete_cookie(response, LOGIN_COOKIE)
    return response


@router.get(
    "/auth/login",
    response_class=RedirectResponse,
    dependencies=[PUBLIC, Depends(login_rate_limit)],
)
def login(request: Request, db: DB) -> RedirectResponse:
    """Départ vers la page de connexion de Zitadel."""
    instant = now(request)
    login_request = LoginRequest(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        code_verifier=secrets.token_urlsafe(64),
        created_at=instant,
        expires_at=instant + LOGIN_REQUEST_LIFETIME,
    )
    try:
        url = _provider(request).authorization_url(
            state=login_request.state,
            nonce=login_request.nonce or "",
            code_verifier=login_request.code_verifier or "",
            redirect_uri=_callback_url(request),
        )
    except OidcError as exc:
        return _failure(str(exc))
    db.add(login_request)
    response = RedirectResponse(url, status_code=302)
    # Lie le retour à CE navigateur : sans ce cookie, un retour est refusé (connexion forcée).
    _set_cookie(response, LOGIN_COOKIE, login_request.state, LOGIN_REQUEST_LIFETIME)
    return response


@router.get(
    "/auth/callback",
    response_class=RedirectResponse,
    dependencies=[PUBLIC, Depends(login_rate_limit)],
)
def callback(
    request: Request,
    db: DB,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Retour de Zitadel : vérifie tout, puis ouvre la session."""
    if error:
        return _failure("erreur renvoyée par le fournisseur")
    if not code or not state:
        return _failure("paramètres manquants")
    marker = request.cookies.get(LOGIN_COOKIE, "")
    if not hmac.compare_digest(marker.encode(), state.encode()):
        return _failure("retour sans le cookie du navigateur de départ")

    instant = now(request)
    login_request = db.execute(
        select(LoginRequest).where(LoginRequest.state == state).with_for_update()
    ).scalar_one_or_none()
    if login_request is None or login_request.consumed_at is not None:
        return _failure("demande inconnue ou déjà utilisée")
    nonce, verifier = login_request.nonce, login_request.code_verifier
    # Usage unique, et plus rien d'utile en base, même en cas d'échec ensuite.
    login_request.consumed_at = instant
    login_request.nonce = None
    login_request.code_verifier = None
    if instant >= login_request.expires_at or not nonce or not verifier:
        return _failure("demande expirée")

    try:
        identity = _provider(request).exchange_code(
            code=code,
            code_verifier=verifier,
            redirect_uri=_callback_url(request),
            nonce=nonce,
        )
    except OidcError as exc:
        return _failure(str(exc))

    user = db.execute(select(User).where(User.idp_subject == identity.sub)).scalar_one_or_none()
    if user is None:
        return _failure("compte inconnu de Jini")
    if user.status == "pending":
        return _failure("compte en attente d'une décision")
    if user.status != "active":
        return _failure("compte désactivé")

    token = open_session(
        db,
        user=user,
        identity=identity,
        instant=instant,
        settings=_app_settings(request),
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        passkey_count=read_passkey_count(request, identity.sub),
    )
    response = RedirectResponse(HOME_PAGE, status_code=302)
    _delete_cookie(response, LOGIN_COOKIE)
    _set_cookie(
        response,
        COOKIE_SESSION,
        token,
        timedelta(hours=_app_settings(request).session_max_hours),
    )
    return response


class SessionState(BaseModel):
    csrf_token: str
    expires_at: datetime
    # Fin si plus rien ne se passe : l'interface prévient deux minutes avant (ADR-0062).
    closes_at: datetime


@router.get("/auth/session", response_model=SessionState)
def session_state(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.OWN_SESSION_MANAGE)],
    db: DB,
) -> SessionState:
    """Jeton CSRF de la session, à joindre aux requêtes modifiantes (en-tête X-CSRF-Token), et
    l'heure où elle se fermera."""
    row = db.get_one(UserSession, session.id)
    return SessionState(
        csrf_token=session.csrf_token,
        expires_at=session.expires_at,
        closes_at=closes_at(db, row, now(request), _app_settings(request)),
    )


class LogoutResponse(BaseModel):
    logout_url: str


@router.post("/auth/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    response: Response,
    session: Annotated[CurrentSession, requires(Permission.OWN_SESSION_MANAGE, csrf=True)],
    db: DB,
) -> LogoutResponse:
    """Ferme la session Jini ; le navigateur part ensuite fermer la session Zitadel."""
    row = db.get(UserSession, session.id, with_for_update=True)
    id_token = row.id_token if row is not None else None
    if row is not None and row.ended_at is None:
        instant = now(request)
        end_session(row, instant, "logout")
        # Import tardif : la messagerie lit les droits définis dans ce paquet.
        from jini.messaging import push

        push.silence(db, session.user_id, instant, session.id)
        audit_session(
            db,
            "session.closed",
            row,
            actor_id=session.user_id,
            instant=instant,
            before={"status": "open"},
            after={"status": "ended", "reason": "logout"},
            context=Context(
                ip_address=request.client.host if request.client else None,
                user_agent=request.headers.get("user-agent"),
            ),
        )
    _delete_cookie(response, COOKIE_SESSION)
    home = post_logout_url(_app_settings(request).app_url)
    try:
        url = _provider(request).logout_url(home, id_token)
    except OidcError as exc:
        # La session Jini se ferme quoi qu'il arrive chez Zitadel, qui redemandera de toute façon
        # une authentification complète à la prochaine connexion.
        logger.warning("Déconnexion de Zitadel impossible : %s", exc)
        url = home
    return LogoutResponse(logout_url=url)


class AccountResponse(BaseModel):
    # Son propre prénom (fiche d'annuaire), pour l'accueil ; None sans fiche.
    given_name: str | None
    # Sa propre fiche, pour « Mon compte » : nom, adresse et choix de photo en cours.
    user_id: uuid.UUID
    family_name: str | None
    email: str | None
    photo: uuid.UUID | None
    connected_at: datetime
    session_expires_at: datetime
    previous_login_at: datetime | None
    # Ses propres rôles et permissions (jamais ceux d'une autre personne) : menu filtré.
    functions: list[str]
    capacities: list[str]
    # Salarié, ou l'a été : « Mes fiches de paie » n'a de sens que pour lui.
    employed: bool
    permissions: list[str]
    # Rôle sensible connecté sans passkey : l'interface propose de se reconnecter avec elle.
    passkey_required: bool
    # Passkeys enregistrées dans Zitadel (None : inconnu) ; un rôle sensible en exige deux
    # (D19, ADR-0023) : l'interface propose d'en ajouter une.
    passkey_count: int | None
    second_passkey_required: bool
    # Une initialisation attend sa confirmation ou sa contestation (ADR-0022).
    bootstrap_review_pending: bool


def _account(request: Request, db: Session, session: CurrentSession) -> AccountResponse:
    roles = roles_of(db, session.user_id, now(request))
    profile = db.get(PersonProfile, session.user_id)
    photo = current_photos(db, [session.user_id]).get(session.user_id)
    return AccountResponse(
        given_name=profile.given_name if profile else None,
        user_id=session.user_id,
        family_name=profile.family_name if profile else None,
        email=profile.email if profile else None,
        photo=photo.id if photo else None,
        connected_at=session.created_at,
        session_expires_at=session.expires_at,
        previous_login_at=session.previous_login_at,
        functions=sorted(roles.functions),
        capacities=sorted(roles.capacities),
        employed=employed(db, session.user_id, roles),
        permissions=sorted(effective_permissions(roles, session.amr, session.passkey_count)),
        passkey_required=passkey_missing(roles, session.amr),
        passkey_count=session.passkey_count,
        second_passkey_required=second_passkey_missing(roles, session.passkey_count),
        bootstrap_review_pending=review_pending_for(db, session.user_id),
    )


@router.get("/me", response_model=AccountResponse)
def my_account(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.OWN_ACCOUNT_READ)],
    db: DB,
) -> AccountResponse:
    return _account(request, db, session)


def _subject(db: Session, session: CurrentSession) -> str:
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(status_code=401)
    return user.idp_subject


@router.post(
    "/me/passkeys/refresh",
    response_model=AccountResponse,
    dependencies=[Depends(passkey_rate_limit)],
)
def refresh_passkeys(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.OWN_SESSION_MANAGE, csrf=True)],
    db: DB,
) -> AccountResponse:
    """Relève à nouveau ses passkeys dans Zitadel, après en avoir ajouté une (ADR-0023)."""
    count = read_passkey_count(request, _subject(db, session))
    row = db.get(UserSession, session.id, with_for_update=True)
    if row is not None and count != row.passkey_count:
        # Nombres bruts : un nombre inconnu (None) est une valeur admise du journal.
        before: dict[str, str | int | None] = {"passkey_count": row.passkey_count}
        row.passkey_count = count
        audit_session(
            db,
            "session.passkeys_counted",
            row,
            actor_id=session.user_id,
            instant=now(request),
            before=before,
            after={"passkey_count": count},
        )
    return _account(request, db, replace(session, passkey_count=count))


@router.get(
    "/me/passkeys/setup",
    response_class=RedirectResponse,
    dependencies=[Depends(passkey_rate_limit)],
)
def passkey_setup(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.OWN_SESSION_MANAGE)],
    db: DB,
) -> RedirectResponse:
    """Vers la page d'ajout d'une passkey de Zitadel, pour la personne connectée seulement."""
    url = setup_url(request, _subject(db, session))
    if url is None:
        raise HTTPException(
            status_code=503,
            detail={"code": "passkey_setup_unavailable", "message": "Réessayez plus tard."},
        )
    return RedirectResponse(url, status_code=302)
