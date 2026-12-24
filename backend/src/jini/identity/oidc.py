"""Client OIDC de Jini (BFF) : Authorization Code + PKCE (S256), client confidentiel.

Tout le protocole et la cryptographie sont délégués à Authlib et joserfc (CLAUDE.md, sécurité
n°2) : construction de l'URL d'autorisation, échange du code, vérification de la signature et des
claims de l'ID token. Seul le résultat vérifié (sub, auth_time, amr)
sort d'ici, avec l'ID token brut que le backend garde côté serveur le temps de la session (pour
fermer la session Zitadel à la déconnexion, SPEC §10.2). Le jeton d'accès est oublié.
"""

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import httpx2 as httpx
from authlib.integrations.httpx_client import OAuth2Client
from authlib.oidc.core import CodeIDToken
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

from jini.config import Settings

logger = logging.getLogger("jini.security")

# Zitadel signe ses ID tokens en RS256 ; tout autre algorithme est refusé (pas de « none »,
# pas de HMAC : une clé publique ne doit jamais servir de secret).
ALGORITHMS = ["RS256"]
# Décalage d'horloge toléré entre Zitadel et Jini.
CLOCK_SKEW_SECONDS = 60
HTTP_TIMEOUT_SECONDS = 10
# Lecture du document de découverte : courte, et un échec vaut quelques secondes pour tous. Sinon
# des connexions anonymes répétées font attendre tout Jini (H2, audit du 24/12/2026).
DISCOVERY_TIMEOUT_SECONDS = 5
DISCOVERY_PAUSE_SECONDS = 10.0


class OidcError(Exception):
    """Échec du protocole. Le message va dans les journaux, jamais au client."""


@dataclass(frozen=True)
class VerifiedIdentity:
    sub: str
    auth_time: datetime | None
    amr: list[str]
    # Jamais affiché (repr) : il ne doit pas finir dans un journal.
    id_token: str = field(repr=False)


def callback_url(app_url: str) -> str:
    """Adresse de retour de Zitadel vers Jini (déclarée dans l'application OIDC)."""
    return f"{app_url.rstrip('/')}/api/auth/callback"


def passkey_return_url(app_url: str) -> str:
    """Où Zitadel renvoie après l'ajout d'une passkey hors d'une connexion (« Continuer ») :
    « Mon compte », qui relève aussitôt les passkeys."""
    return f"{app_url.rstrip('/')}/account?passkey=added"


def post_logout_url(app_url: str) -> str:
    """Adresse où Zitadel renvoie le navigateur après la déconnexion."""
    return f"{app_url.rstrip('/')}/"


class OidcProvider:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self._settings = settings
        self._transport = transport
        self._metadata: dict[str, Any] | None = None
        self._unreachable_until = 0.0
        self._lock = threading.Lock()

    @property
    def issuer(self) -> str:
        return self._settings.oidc_issuer.rstrip("/")

    def _http(self) -> httpx.Client:
        return httpx.Client(
            transport=self._transport, timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=False
        )

    def _client(self, redirect_uri: str) -> OAuth2Client:
        client_id, secret = self._settings.oidc_client_credentials()
        return OAuth2Client(
            client_id=client_id,
            client_secret=secret.get_secret_value(),
            # Authentification du client : client_secret_basic (méthode par défaut d'Authlib,
            # celle configurée chez Zitadel ; vérifiée par le fournisseur simulé des tests).
            scope="openid",
            redirect_uri=redirect_uri,
            code_challenge_method="S256",
            transport=self._transport,
            timeout=HTTP_TIMEOUT_SECONDS,
            follow_redirects=False,
        )

    def metadata(self) -> dict[str, Any]:
        """Document de découverte, mis en cache ; l'émetteur annoncé doit être celui attendu."""
        with self._lock:
            if self._metadata is None:
                if time.monotonic() < self._unreachable_until:
                    raise OidcError("Zitadel injoignable il y a un instant")
                try:
                    with self._http() as http:
                        response = http.get(
                            f"{self.issuer}/.well-known/openid-configuration",
                            timeout=DISCOVERY_TIMEOUT_SECONDS,
                        )
                    response.raise_for_status()
                    metadata: dict[str, Any] = response.json()
                except (httpx.HTTPError, ValueError) as exc:
                    self._unreachable_until = time.monotonic() + DISCOVERY_PAUSE_SECONDS
                    raise OidcError(f"Zitadel injoignable ({exc.__class__.__name__})") from exc
                if str(metadata.get("issuer", "")).rstrip("/") != self.issuer:
                    raise OidcError("émetteur annoncé différent de l'émetteur configuré")
                self._metadata = metadata
            return self._metadata

    def authorization_url(
        self, *, state: str, nonce: str, code_verifier: str, redirect_uri: str
    ) -> str:
        with self._client(redirect_uri) as client:
            url, _ = client.create_authorization_url(
                self.metadata()["authorization_endpoint"],
                state=state,
                code_verifier=code_verifier,
                nonce=nonce,
                ui_locales="fr",
                # Authentification complète à chaque connexion à Jini, même si une session
                # Zitadel survit (appareil partagé ; décision du porteur, 9 novembre 2026).
                prompt="login",
            )
        return str(url)

    def logout_url(self, post_logout_redirect_uri: str, id_token: str | None) -> str:
        """Déconnexion côté Zitadel (OIDC RP-Initiated Logout). Avec l'ID token, Zitadel sait
        quelle session fermer sans demander à l'utilisateur de choisir son compte."""
        client_id, _ = self._settings.oidc_client_credentials()
        parameters = {"client_id": client_id, "post_logout_redirect_uri": post_logout_redirect_uri}
        if id_token:
            parameters["id_token_hint"] = id_token
        return f"{self.metadata()['end_session_endpoint']}?{urlencode(parameters)}"

    def exchange_code(
        self, *, code: str, code_verifier: str, redirect_uri: str, nonce: str
    ) -> VerifiedIdentity:
        """Échange le code contre l'ID token et le vérifie entièrement ; les jetons sont oubliés."""
        metadata = self.metadata()
        try:
            with self._client(redirect_uri) as client:
                tokens = client.fetch_token(
                    metadata["token_endpoint"],
                    grant_type="authorization_code",
                    code=code,
                    code_verifier=code_verifier,
                )
        except Exception as exc:  # erreur réseau ou refus du fournisseur
            raise OidcError(f"échange du code refusé ({exc.__class__.__name__})") from exc
        id_token = tokens.get("id_token")
        if not isinstance(id_token, str):
            raise OidcError("réponse sans ID token")
        return self._verify(id_token, nonce)

    def _verify(self, id_token: str, nonce: str) -> VerifiedIdentity:
        client_id, _ = self._settings.oidc_client_credentials()
        # Clés relues à chaque connexion : une rotation chez Zitadel est prise en compte aussitôt.
        try:
            with self._http() as http:
                response = http.get(self.metadata()["jwks_uri"])
        except httpx.HTTPError as exc:
            raise OidcError(f"Zitadel injoignable ({exc.__class__.__name__})") from exc
        if response.status_code != 200:
            raise OidcError("clés publiques indisponibles")
        try:
            keys = KeySet.import_key_set(response.json())
            token = jwt.decode(id_token, keys, algorithms=ALGORITHMS)
            claims = CodeIDToken(
                token.claims,
                token.header,
                options={
                    "iss": {"essential": True, "value": self.issuer},
                    "aud": {"essential": True, "value": client_id},
                    "sub": {"essential": True},
                    "exp": {"essential": True},
                    "iat": {"essential": True},
                    "nonce": {"essential": True, "value": nonce},
                },
                params={"nonce": nonce, "client_id": client_id},
            )
            claims.validate(now=int(time.time()), leeway=CLOCK_SKEW_SECONDS)
        except (JoseError, ValueError, TypeError) as exc:
            raise OidcError(f"ID token refusé ({exc.__class__.__name__})") from exc
        if int(claims["iat"]) > time.time() + CLOCK_SKEW_SECONDS:
            raise OidcError("ID token émis dans le futur")
        sub = claims.get("sub")
        if not isinstance(sub, str) or not sub:
            raise OidcError("ID token sans sujet")
        auth_time = claims.get("auth_time")
        amr = claims.get("amr") or []
        return VerifiedIdentity(
            sub=sub,
            auth_time=datetime.fromtimestamp(auth_time, tz=UTC) if auth_time else None,
            amr=[str(m) for m in amr],
            id_token=id_token,
        )
