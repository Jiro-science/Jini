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

journal = logging.getLogger("jini.securite")

# Zitadel signe ses ID tokens en RS256 ; tout autre algorithme est refusé (pas de « none »,
# pas de HMAC : une clé publique ne doit jamais servir de secret).
ALGORITHMES = ["RS256"]
# Décalage d'horloge toléré entre Zitadel et Jini.
TOLERANCE_SECONDES = 60
DELAI_HTTP_SECONDES = 10


class OidcError(Exception):
    """Échec du protocole. Le message va dans les journaux, jamais au client."""


@dataclass(frozen=True)
class IdentiteVerifiee:
    sub: str
    auth_time: datetime | None
    amr: list[str]
    # Jamais affiché (repr) : il ne doit pas finir dans un journal.
    id_token: str = field(repr=False)


def adresse_retour(app_url: str) -> str:
    """Adresse de retour de Zitadel vers Jini (déclarée dans l'application OIDC)."""
    return f"{app_url.rstrip('/')}/api/auth/callback"


def adresse_apres_deconnexion(app_url: str) -> str:
    """Adresse où Zitadel renvoie le navigateur après la déconnexion."""
    return f"{app_url.rstrip('/')}/"


class FournisseurOidc:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self._settings = settings
        self._transport = transport
        self._metadonnees: dict[str, Any] | None = None
        self._verrou = threading.Lock()

    @property
    def issuer(self) -> str:
        return self._settings.oidc_issuer.rstrip("/")

    def _http(self) -> httpx.Client:
        return httpx.Client(
            transport=self._transport, timeout=DELAI_HTTP_SECONDES, follow_redirects=False
        )

    def _client(self, redirect_uri: str) -> OAuth2Client:
        client_id, secret = self._settings.identifiants_oidc()
        return OAuth2Client(
            client_id=client_id,
            client_secret=secret.get_secret_value(),
            # Authentification du client : client_secret_basic (méthode par défaut d'Authlib,
            # celle configurée chez Zitadel ; vérifiée par le fournisseur simulé des tests).
            scope="openid",
            redirect_uri=redirect_uri,
            code_challenge_method="S256",
            transport=self._transport,
            timeout=DELAI_HTTP_SECONDES,
            follow_redirects=False,
        )

    def metadonnees(self) -> dict[str, Any]:
        """Document de découverte, mis en cache ; l'émetteur annoncé doit être celui attendu."""
        with self._verrou:
            if self._metadonnees is None:
                with self._http() as http:
                    reponse = http.get(f"{self.issuer}/.well-known/openid-configuration")
                reponse.raise_for_status()
                metadonnees: dict[str, Any] = reponse.json()
                if str(metadonnees.get("issuer", "")).rstrip("/") != self.issuer:
                    raise OidcError("émetteur annoncé différent de l'émetteur configuré")
                self._metadonnees = metadonnees
            return self._metadonnees

    def url_autorisation(
        self, *, state: str, nonce: str, code_verifier: str, redirect_uri: str
    ) -> str:
        with self._client(redirect_uri) as client:
            url, _ = client.create_authorization_url(
                self.metadonnees()["authorization_endpoint"],
                state=state,
                code_verifier=code_verifier,
                nonce=nonce,
                ui_locales="fr",
                # Authentification complète à chaque connexion à Jini, même si une session
                # Zitadel survit (appareil partagé ; décision du porteur, 9 novembre 2026).
                prompt="login",
            )
        return str(url)

    def url_deconnexion(self, post_logout_redirect_uri: str, id_token: str | None) -> str:
        """Déconnexion côté Zitadel (OIDC RP-Initiated Logout). Avec l'ID token, Zitadel sait
        quelle session fermer sans demander à l'utilisateur de choisir son compte."""
        client_id, _ = self._settings.identifiants_oidc()
        parametres = {"client_id": client_id, "post_logout_redirect_uri": post_logout_redirect_uri}
        if id_token:
            parametres["id_token_hint"] = id_token
        return f"{self.metadonnees()['end_session_endpoint']}?{urlencode(parametres)}"

    def echanger_code(
        self, *, code: str, code_verifier: str, redirect_uri: str, nonce: str
    ) -> IdentiteVerifiee:
        """Échange le code contre l'ID token et le vérifie entièrement ; les jetons sont oubliés."""
        metadonnees = self.metadonnees()
        try:
            with self._client(redirect_uri) as client:
                jetons = client.fetch_token(
                    metadonnees["token_endpoint"],
                    grant_type="authorization_code",
                    code=code,
                    code_verifier=code_verifier,
                )
        except Exception as erreur:  # erreur réseau ou refus du fournisseur
            raise OidcError(f"échange du code refusé ({erreur.__class__.__name__})") from erreur
        id_token = jetons.get("id_token")
        if not isinstance(id_token, str):
            raise OidcError("réponse sans ID token")
        return self._verifier(id_token, nonce)

    def _verifier(self, id_token: str, nonce: str) -> IdentiteVerifiee:
        client_id, _ = self._settings.identifiants_oidc()
        # Clés relues à chaque connexion : une rotation chez Zitadel est prise en compte aussitôt.
        with self._http() as http:
            reponse = http.get(self.metadonnees()["jwks_uri"])
        if reponse.status_code != 200:
            raise OidcError("clés publiques indisponibles")
        try:
            cles = KeySet.import_key_set(reponse.json())
            jeton = jwt.decode(id_token, cles, algorithms=ALGORITHMES)
            claims = CodeIDToken(
                jeton.claims,
                jeton.header,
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
            claims.validate(now=int(time.time()), leeway=TOLERANCE_SECONDES)
        except (JoseError, ValueError, TypeError) as erreur:
            raise OidcError(f"ID token refusé ({erreur.__class__.__name__})") from erreur
        if int(claims["iat"]) > time.time() + TOLERANCE_SECONDES:
            raise OidcError("ID token émis dans le futur")
        sub = claims.get("sub")
        if not isinstance(sub, str) or not sub:
            raise OidcError("ID token sans sujet")
        auth_time = claims.get("auth_time")
        amr = claims.get("amr") or []
        return IdentiteVerifiee(
            sub=sub,
            auth_time=datetime.fromtimestamp(auth_time, tz=UTC) if auth_time else None,
            amr=[str(m) for m in amr],
            id_token=id_token,
        )
