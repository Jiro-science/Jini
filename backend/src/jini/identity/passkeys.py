"""Passkeys d'une personne : relevé dans Zitadel et lien vers la page d'ajout (ADR-0023).

D19 : un rôle sensible a au moins deux passkeys. Jini ne les enregistre pas lui-même (sécurité
n°2) : la page `passkey/set` de Zitadel le fait, dans la session Zitadel de la personne, sans
aucun droit de plus pour le compte de service (ADR-0020). Jini compte seulement les passkeys,
à la connexion et quand la personne le demande, et garde ce nombre sur sa session.

Si Zitadel ne répond pas, le nombre est inconnu (`None`) : un rôle sensible reste en attente,
jamais l'inverse (refus par défaut).
"""

import logging
from urllib.parse import urlencode

import httpx2 as httpx
from fastapi import Request

from jini.config import Settings
from jini.identity.zitadel_accounts import PasskeyRegistry, ZitadelAccounts
from jini.identity.zitadel_config import ZitadelConfigError

logger = logging.getLogger("jini.identity")

# D19 revu par le porteur le 21/12/2026 (ADR-0050) : une passkey suffit pour un rôle sensible ;
# chacun peut en ajouter d'autres sur ses autres appareils. Un nombre inconnu reste un refus.
REQUIRED_PASSKEYS = 1


def registry(request: Request) -> PasskeyRegistry | None:
    """Client Zitadel de l'application, créé au premier usage ; aucun sans compte de service."""
    state = request.app.state
    if state.passkey_registry is None:
        settings: Settings = state.settings
        if settings.zitadel_service_token_file is None:
            return None
        state.passkey_registry = ZitadelAccounts(settings)
    found: PasskeyRegistry = state.passkey_registry
    return found


def read_passkey_count(request: Request, subject: str) -> int | None:
    """Nombre de passkeys dans Zitadel, ou `None` s'il ne répond pas (détails dans les logs)."""
    try:
        accounts = registry(request)
        return None if accounts is None else accounts.passkey_count(subject)
    except (ZitadelConfigError, httpx.HTTPError, OSError) as exc:
        logger.warning("Passkeys non relevées : %s", type(exc).__name__)
        return None


def setup_url(request: Request, subject: str) -> str | None:
    """Page d'ajout d'une passkey de Zitadel pour cette personne, ou `None` si indisponible.
    L'adresse part de l'émetteur OIDC configuré : jamais d'une adresse reçue de l'extérieur."""
    try:
        accounts = registry(request)
        if accounts is None:
            return None
        login_name = accounts.login_name(subject)
    except (ZitadelConfigError, httpx.HTTPError, OSError) as exc:
        logger.warning("Lien d'ajout de passkey indisponible : %s", type(exc).__name__)
        return None
    settings: Settings = request.app.state.settings
    query = urlencode({"loginName": login_name})
    return f"{settings.oidc_issuer.rstrip('/')}/ui/v2/login/passkey/set?{query}"
