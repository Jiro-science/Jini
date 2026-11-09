"""Routes de connexion (BFF) et page « Mon compte ».

Parcours : /api/auth/login (départ vers Zitadel) → page de connexion de Zitadel →
/api/auth/callback (retour, ouverture de la session) → /compte. Tout échec renvoie vers
/connexion?erreur=1, sans détail : la raison exacte ne va que dans les journaux.
"""

import hmac
import logging
import secrets
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jini.config import Settings
from jini.db.session import session_bd
from jini.http.debit import LimiteDebit
from jini.identity.models import LoginRequest, User, UserSession
from jini.identity.oidc import FournisseurOidc, OidcError
from jini.identity.sessions import (
    COOKIE_SESSION,
    SessionAvecCsrf,
    SessionValide,
    maintenant,
    ouvrir_session,
    terminer,
)

journal = logging.getLogger("jini.securite")

router = APIRouter(tags=["identity"])
BD = Annotated[Session, Depends(session_bd)]

COOKIE_CONNEXION = "__Host-jini_connexion"
DUREE_DEMANDE = timedelta(minutes=10)
PAGE_COMPTE = "/compte"
PAGE_ECHEC = "/connexion?erreur=1"
# Routes de connexion : 20 passages par minute et par adresse suffisent largement à un humain.
MAXIMUM_CONNEXIONS, FENETRE_CONNEXIONS_SECONDES = 20, 60


async def limite_connexion(requete: Request) -> None:
    """Limiteur propre à chaque application (ses compteurs ne sont pas partagés)."""
    etat = requete.app.state
    limite: LimiteDebit | None = getattr(etat, "limite_connexion", None)
    if limite is None:
        limite = LimiteDebit(MAXIMUM_CONNEXIONS, FENETRE_CONNEXIONS_SECONDES)
        etat.limite_connexion = limite
    await limite(requete)


def _fournisseur(requete: Request) -> FournisseurOidc:
    fournisseur: FournisseurOidc = requete.app.state.fournisseur_oidc
    return fournisseur


def _reglages(requete: Request) -> Settings:
    reglages: Settings = requete.app.state.settings
    return reglages


def _adresse_retour(requete: Request) -> str:
    return f"{_reglages(requete).app_url.rstrip('/')}/api/auth/callback"


def _poser_cookie(reponse: Response, nom: str, valeur: str, duree: timedelta) -> None:
    reponse.set_cookie(
        nom,
        valeur,
        max_age=int(duree.total_seconds()),
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def _retirer_cookie(reponse: Response, nom: str) -> None:
    reponse.delete_cookie(nom, path="/", secure=True, httponly=True, samesite="lax")


@router.get("/auth/login", dependencies=[Depends(limite_connexion)])
def connexion(requete: Request, db: BD) -> RedirectResponse:
    """Départ vers la page de connexion de Zitadel."""
    instant = maintenant(requete)
    demande = LoginRequest(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        code_verifier=secrets.token_urlsafe(64),
        created_at=instant,
        expires_at=instant + DUREE_DEMANDE,
    )
    url = _fournisseur(requete).url_autorisation(
        state=demande.state,
        nonce=demande.nonce or "",
        code_verifier=demande.code_verifier or "",
        redirect_uri=_adresse_retour(requete),
    )
    db.add(demande)
    reponse = RedirectResponse(url, status_code=302)
    # Lie le retour à CE navigateur : sans ce cookie, un retour est refusé (connexion forcée).
    _poser_cookie(reponse, COOKIE_CONNEXION, demande.state, DUREE_DEMANDE)
    return reponse


def _echec(raison: str) -> RedirectResponse:
    journal.warning("Connexion refusée : %s", raison)
    reponse = RedirectResponse(PAGE_ECHEC, status_code=302)
    _retirer_cookie(reponse, COOKIE_CONNEXION)
    return reponse


@router.get("/auth/callback", dependencies=[Depends(limite_connexion)])
def retour(
    requete: Request,
    db: BD,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Retour de Zitadel : vérifie tout, puis ouvre la session."""
    if error:
        return _echec("erreur renvoyée par le fournisseur")
    if not code or not state:
        return _echec("paramètres manquants")
    marque = requete.cookies.get(COOKIE_CONNEXION, "")
    if not hmac.compare_digest(marque.encode(), state.encode()):
        return _echec("retour sans le cookie du navigateur de départ")

    instant = maintenant(requete)
    demande = db.execute(
        select(LoginRequest).where(LoginRequest.state == state).with_for_update()
    ).scalar_one_or_none()
    if demande is None or demande.consumed_at is not None:
        return _echec("demande inconnue ou déjà utilisée")
    nonce, verificateur = demande.nonce, demande.code_verifier
    # Usage unique, et plus rien d'utile en base, même en cas d'échec ensuite.
    demande.consumed_at = instant
    demande.nonce = None
    demande.code_verifier = None
    if instant >= demande.expires_at or not nonce or not verificateur:
        return _echec("demande expirée")

    try:
        identite = _fournisseur(requete).echanger_code(
            code=code,
            code_verifier=verificateur,
            redirect_uri=_adresse_retour(requete),
            nonce=nonce,
        )
    except OidcError as erreur:
        return _echec(str(erreur))

    compte = db.execute(select(User).where(User.idp_subject == identite.sub)).scalar_one_or_none()
    if compte is None:
        return _echec("compte inconnu de Jini")
    if compte.status != "active":
        return _echec("compte désactivé")

    jeton = ouvrir_session(
        db,
        compte=compte,
        identite=identite,
        instant=instant,
        settings=_reglages(requete),
        ip=requete.client.host if requete.client else None,
        agent=requete.headers.get("user-agent"),
    )
    reponse = RedirectResponse(PAGE_COMPTE, status_code=302)
    _retirer_cookie(reponse, COOKIE_CONNEXION)
    _poser_cookie(
        reponse,
        COOKIE_SESSION,
        jeton,
        timedelta(hours=_reglages(requete).session_duree_max_heures),
    )
    return reponse


class EtatSession(BaseModel):
    csrf_token: str
    expires_at: datetime


@router.get("/auth/session", response_model=EtatSession)
def etat_session(session: SessionValide) -> EtatSession:
    """Jeton CSRF de la session, à joindre aux requêtes modifiantes (en-tête X-CSRF-Token)."""
    return EtatSession(csrf_token=session.csrf_token, expires_at=session.expires_at)


class Deconnexion(BaseModel):
    logout_url: str


@router.post("/auth/logout", response_model=Deconnexion)
def deconnexion(
    requete: Request,
    reponse: Response,
    session: SessionAvecCsrf,
    db: BD,
) -> Deconnexion:
    """Ferme la session Jini ; le navigateur part ensuite fermer la session Zitadel."""
    ligne = db.get(UserSession, session.id, with_for_update=True)
    if ligne is not None and ligne.ended_at is None:
        terminer(ligne, maintenant(requete), "logout")
    _retirer_cookie(reponse, COOKIE_SESSION)
    url = _fournisseur(requete).url_deconnexion(f"{_reglages(requete).app_url.rstrip('/')}/")
    return Deconnexion(logout_url=url)


class MonCompte(BaseModel):
    connected_at: datetime
    session_expires_at: datetime
    previous_login_at: datetime | None


@router.get("/me", response_model=MonCompte)
def mon_compte(session: SessionValide, db: BD) -> MonCompte:
    precedente = db.execute(
        select(func.max(UserSession.created_at)).where(
            UserSession.user_id == session.user_id, UserSession.id != session.id
        )
    ).scalar_one()
    return MonCompte(
        connected_at=session.created_at,
        session_expires_at=session.expires_at,
        previous_login_at=precedente,
    )
