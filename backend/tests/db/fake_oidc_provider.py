"""Fournisseur OIDC simulé (rôle de Zitadel dans les tests de la couture 1).

Il sert la découverte, les clés publiques (JWKS) et le point de jeton, signe de vrais ID tokens
(RS256) et vérifie ce qu'un vrai fournisseur vérifie : authentification du client, code à usage
unique, adresse de retour et PKCE (S256). `authorize` joue le rôle de la page de connexion :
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


def _key(kid: str) -> RSAKey:
    return RSAKey.generate_key(2048, parameters={"kid": kid, "use": "sig", "alg": "RS256"})


class FakeOidcProvider:
    def __init__(self) -> None:
        self.key = _key("cle-1")
        self.codes: dict[str, dict[str, Any]] = {}
        self.token_requests: list[httpx.Request] = []

    # --- Page de connexion simulée ---

    def authorize(
        self,
        authorization_url: str,
        sub: str,
        *,
        claims: dict[str, Any] | None = None,
        key: RSAKey | None = None,
        algorithm: str = "RS256",
    ) -> dict[str, str]:
        """Valide la demande comme Zitadel, puis renvoie les paramètres du retour (code, state).
        `claims` remplace des claims de l'ID token (falsifications), `key` signe avec une autre
        clé."""
        parts = urlsplit(authorization_url)
        assert f"{parts.scheme}://{parts.netloc}" == ISSUER
        assert parts.path == "/oauth/v2/authorize"
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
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
            "key": key,
            "algorithm": algorithm,
        }
        return {"code": code, "state": q["state"]}

    # --- Points d'accès HTTP ---

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._respond)

    def _respond(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == "/.well-known/openid-configuration":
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
        if request.method == "GET" and path == "/oauth/v2/keys":
            return httpx.Response(200, json=KeySet([self.key]).as_dict(private=False))
        if request.method == "POST" and path == "/oauth/v2/token":
            self.token_requests.append(request)
            return self._token(request)
        return httpx.Response(404)

    def _token(self, request: httpx.Request) -> httpx.Response:
        expected = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
        if request.headers.get("authorization") != f"Basic {expected}":
            return httpx.Response(401, json={"error": "invalid_client"})
        body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        login_request = self.codes.pop(body.get("code", ""), None)
        if login_request is None or body.get("grant_type") != "authorization_code":
            return httpx.Response(400, json={"error": "invalid_grant"})
        verifier = body.get("code_verifier", "")
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        if (
            challenge != login_request["challenge"]
            or body.get("redirect_uri") != login_request["redirect_uri"]
        ):
            return httpx.Response(400, json={"error": "invalid_grant"})
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "sub": login_request["sub"],
            "aud": [CLIENT_ID],
            "azp": CLIENT_ID,
            "exp": now + 300,
            "iat": now,
            "auth_time": now,
            "nonce": login_request["nonce"],
            "amr": ["pwd", "mfa", "otp"],
        } | login_request["claims"]
        if login_request["algorithm"] == "HS256":
            id_token = self._hmac_token_with_public_key(claims)
        else:
            key = login_request["key"] or self.key
            id_token = jwt.encode({"alg": login_request["algorithm"], "kid": key.kid}, claims, key)
        return httpx.Response(
            200,
            json={
                "access_token": "fake-access-token",
                "token_type": "Bearer",
                "expires_in": 300,
                "id_token": id_token,
            },
        )

    def _hmac_token_with_public_key(self, claims: dict[str, Any]) -> str:
        """Attaque par confusion d'algorithme : HS256 avec la clé PUBLIQUE comme secret HMAC.
        Fabriqué à la main : les bibliothèques sérieuses refusent de le produire."""

        def b64(data: bytes) -> str:
            return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

        header = b64(json.dumps({"alg": "HS256", "kid": self.key.kid}).encode())
        payload = b64(json.dumps(claims).encode())
        secret = self.key.as_pem(private=False)
        signature = hmac.new(secret, f"{header}.{payload}".encode(), hashlib.sha256).digest()
        return f"{header}.{payload}.{b64(signature)}"


def other_key() -> RSAKey:
    """Clé d'un attaquant, inconnue du fournisseur, mais avec le même identifiant de clé."""
    return _key("cle-1")
