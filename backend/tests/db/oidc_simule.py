"""Fournisseur OIDC simulé (rôle de Zitadel dans les tests de la couture 1).

Il sert la découverte, les clés publiques (JWKS) et le point de jeton, signe de vrais ID tokens
(RS256) et vérifie ce qu'un vrai fournisseur vérifie : authentification du client, code à usage
unique, adresse de retour et PKCE (S256). `autoriser` joue le rôle de la page de connexion :
l'utilisateur s'est authentifié, le fournisseur délivre un code.
"""

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2 as httpx
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey

ISSUER = "https://auth.test"
CLIENT_ID = "client-jini-test"
CLIENT_SECRET = "secret-client-de-test"  # noqa: S105 (secret fictif du fournisseur simulé)


def _cle(kid: str) -> RSAKey:
    return RSAKey.generate_key(2048, parameters={"kid": kid, "use": "sig", "alg": "RS256"})


class FournisseurSimule:
    def __init__(self) -> None:
        self.cle = _cle("cle-1")
        self.codes: dict[str, dict[str, Any]] = {}
        self.requetes_jeton: list[httpx.Request] = []

    # --- Page de connexion simulée ---

    def autoriser(
        self,
        url_autorisation: str,
        sub: str,
        *,
        claims: dict[str, Any] | None = None,
        cle: RSAKey | None = None,
        algorithme: str = "RS256",
    ) -> dict[str, str]:
        """Valide la demande comme Zitadel, puis renvoie les paramètres du retour (code, state).
        `claims` remplace des claims de l'ID token (falsifications), `cle` signe avec une autre
        clé."""
        parties = urlsplit(url_autorisation)
        assert f"{parties.scheme}://{parties.netloc}" == ISSUER
        assert parties.path == "/oauth/v2/authorize"
        q = {k: v[0] for k, v in parse_qs(parties.query).items()}
        assert q["client_id"] == CLIENT_ID
        assert q["response_type"] == "code"
        assert q["code_challenge_method"] == "S256"
        code = secrets.token_urlsafe(16)
        self.codes[code] = {
            "sub": sub,
            "nonce": q["nonce"],
            "challenge": q["code_challenge"],
            "redirect_uri": q["redirect_uri"],
            "claims": claims or {},
            "cle": cle,
            "algorithme": algorithme,
        }
        return {"code": code, "state": q["state"]}

    # --- Points d'accès HTTP ---

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._repondre)

    def _repondre(self, requete: httpx.Request) -> httpx.Response:
        chemin = requete.url.path
        if requete.method == "GET" and chemin == "/.well-known/openid-configuration":
            return httpx.Response(
                200,
                json={
                    "issuer": ISSUER,
                    "authorization_endpoint": f"{ISSUER}/oauth/v2/authorize",
                    "token_endpoint": f"{ISSUER}/oauth/v2/token",
                    "jwks_uri": f"{ISSUER}/oauth/v2/keys",
                    "end_session_endpoint": f"{ISSUER}/oidc/v1/end_session",
                    "id_token_signing_alg_values_supported": ["RS256"],
                },
            )
        if requete.method == "GET" and chemin == "/oauth/v2/keys":
            return httpx.Response(200, json=KeySet([self.cle]).as_dict(private=False))
        if requete.method == "POST" and chemin == "/oauth/v2/token":
            self.requetes_jeton.append(requete)
            return self._jeton(requete)
        return httpx.Response(404)

    def _jeton(self, requete: httpx.Request) -> httpx.Response:
        attendu = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
        if requete.headers.get("authorization") != f"Basic {attendu}":
            return httpx.Response(401, json={"error": "invalid_client"})
        corps = {k: v[0] for k, v in parse_qs(requete.content.decode()).items()}
        demande = self.codes.pop(corps.get("code", ""), None)
        if demande is None or corps.get("grant_type") != "authorization_code":
            return httpx.Response(400, json={"error": "invalid_grant"})
        verificateur = corps.get("code_verifier", "")
        defi = (
            base64.urlsafe_b64encode(hashlib.sha256(verificateur.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        if defi != demande["challenge"] or corps.get("redirect_uri") != demande["redirect_uri"]:
            return httpx.Response(400, json={"error": "invalid_grant"})
        maintenant = int(time.time())
        claims = {
            "iss": ISSUER,
            "sub": demande["sub"],
            "aud": [CLIENT_ID],
            "azp": CLIENT_ID,
            "exp": maintenant + 300,
            "iat": maintenant,
            "auth_time": maintenant,
            "nonce": demande["nonce"],
            "amr": ["pwd", "mfa", "otp"],
        } | demande["claims"]
        if demande["algorithme"] == "HS256":
            id_token = self._jeton_hmac_sur_cle_publique(claims)
        else:
            cle = demande["cle"] or self.cle
            id_token = jwt.encode({"alg": demande["algorithme"], "kid": cle.kid}, claims, cle)
        return httpx.Response(
            200,
            json={
                "access_token": "jeton-d-acces-simule",
                "token_type": "Bearer",
                "expires_in": 300,
                "id_token": id_token,
            },
        )

    def _jeton_hmac_sur_cle_publique(self, claims: dict[str, Any]) -> str:
        """Attaque par confusion d'algorithme : HS256 avec la clé PUBLIQUE comme secret HMAC.
        Fabriqué à la main : les bibliothèques sérieuses refusent de le produire."""

        def b64(donnees: bytes) -> str:
            return base64.urlsafe_b64encode(donnees).rstrip(b"=").decode()

        entete = b64(json.dumps({"alg": "HS256", "kid": self.cle.kid}).encode())
        charge = b64(json.dumps(claims).encode())
        secret = self.cle.as_pem(private=False)
        signature = hmac.new(secret, f"{entete}.{charge}".encode(), hashlib.sha256).digest()
        return f"{entete}.{charge}.{b64(signature)}"


def autre_cle() -> RSAKey:
    """Clé d'un attaquant, inconnue du fournisseur, mais avec le même identifiant de clé."""
    return _cle("cle-1")
