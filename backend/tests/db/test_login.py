"""Connexion OIDC via Zitadel, backend en BFF (ticket #11, SPEC §10.2).

Couture 1 : l'API HTTP de bout en bout contre un vrai PostgreSQL ; Zitadel est remplacé par un
fournisseur OIDC simulé qui signe de vrais ID tokens et vérifie PKCE.
"""

import time
from collections.abc import Callable
from http.cookies import SimpleCookie
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient
from joserfc import jwt
from sqlalchemy import Engine, text

from jini.audit.verify import verify_chain
from jini.config import Settings
from jini.identity.oidc import OidcProvider

from .fake_oidc_provider import CLIENT_ID, ISSUER, FakeOidcProvider, other_key
from .login_support import (
    APP_URL,
    COOKIE_SESSION,
    LOGIN_COOKIE,
    Clock,
    _set_cookies,
    _sign_in,
    _signed_in,
)

# --- Accès non authentifié ---


@pytest.mark.parametrize("path", ["/api/me", "/api/auth/session"])
def test_unauthenticated_access_denied(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 401
    # Rien ne fuit du compte : la réponse ne porte que le message générique.
    assert set(response.json()) == {"detail"}


def test_unknown_session_cookie_refused(client: TestClient) -> None:
    client.cookies.set(COOKIE_SESSION, "jeton-invente")

    assert client.get("/api/me").status_code == 401


# --- Départ vers Zitadel ---


def test_thirty_people_of_one_office_sign_in_within_a_minute(client: TestClient) -> None:
    """Deux appels par connexion, une seule adresse pour le bureau ; un robot reste freiné."""
    statuses = [client.get("/api/auth/login").status_code for _ in range(61)]

    assert statuses == [302] * 60 + [429]


def test_the_sign_in_limit_is_an_environment_setting(
    application: Any, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JINI_LOGIN_CALLS_PER_MINUTE", "3")
    limit = Settings().login_calls_per_minute
    monkeypatch.setattr(application.state.settings, "login_calls_per_minute", limit)

    assert [client.get("/api/auth/login").status_code for _ in range(4)] == [302] * 3 + [429]


def test_login_redirects_to_zitadel_with_pkce(client: TestClient) -> None:
    response = client.get("/api/auth/login")

    assert response.status_code == 302
    url = urlsplit(response.headers["location"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == f"{ISSUER}/oauth/v2/authorize"
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert q["response_type"] == "code"
    assert q["client_id"] == CLIENT_ID
    assert q["redirect_uri"] == f"{APP_URL}/api/auth/callback"
    assert q["scope"] == "openid"
    assert q["code_challenge_method"] == "S256"
    assert q["ui_locales"] == "fr"
    # Mot de passe et second facteur redemandés à chaque connexion, même avec une session Zitadel.
    assert q["prompt"] == "login"
    assert len(q["code_challenge"]) == 43
    assert len(q["state"]) >= 32 and len(q["nonce"]) >= 32
    # Le navigateur qui part est marqué : seul lui pourra revenir avec ce « state ».
    cookie = _set_cookies(response)[LOGIN_COOKIE]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
    assert "Path=/" in cookie and "Domain" not in cookie


# --- Retour de Zitadel ---


def test_full_flow_opens_session_without_exposing_tokens(
    client: TestClient, idp: FakeOidcProvider, create_user: Callable[..., str]
) -> None:
    sub = create_user()

    response = _sign_in(client, idp, sub)

    assert response.status_code == 302
    assert response.headers["location"] == "/"
    cookies = _set_cookies(response)
    session = cookies[COOKIE_SESSION]
    assert "HttpOnly" in session and "Secure" in session and "SameSite=lax" in session
    assert "Path=/" in session and "Domain" not in session
    # Le cookie de connexion a servi : il est retiré.
    assert "Max-Age=0" in cookies[LOGIN_COOKIE]
    # Aucun jeton de Zitadel n'atteint le navigateur.
    value = SimpleCookie(session)[COOKIE_SESSION].value
    assert not value.startswith("eyJ") and "fake-access-token" not in response.text
    # Le code a été échangé avec l'authentification du client et le vérificateur PKCE.
    body = parse_qs(idp.token_requests[0].content.decode())
    assert "code_verifier" in body and "client_secret" not in body

    user = client.get("/api/me")
    assert user.status_code == 200
    assert set(user.json()) == {
        "user_id",
        "given_name",
        "family_name",
        "email",
        "photo",
        "connected_at",
        "session_expires_at",
        "previous_login_at",
        "functions",
        "capacities",
        "employed",
        "permissions",
        "passkey_required",
        "passkey_count",
        "second_passkey_required",
        "bootstrap_review_pending",
    }
    assert user.json()["bootstrap_review_pending"] is False
    # Passkeys relevées dans Zitadel à la connexion (faux registre : deux).
    assert user.json()["passkey_count"] == 2
    assert user.json()["second_passkey_required"] is False
    # Sans fonction ni qualité : les permissions de base seulement. La page de l'initialisation
    # est filtrée par `policies` : 404 pour qui n'est pas Président ou fondateur du fichier.
    assert user.json()["permissions"] == [
        "assets.use",
        "bootstrap.review",
        "directory.read",
        "files.read_own",
        "files.upload",
        "objectives.use",
        "own_account.read",
        "own_session.manage",
        "payslips.read_own",
        "signatures.use",
        "vault.use",
    ]
    assert user.json()["previous_login_at"] is None


def test_my_account_shows_previous_login(
    client: TestClient, idp: FakeOidcProvider, clock: Clock, create_user: Callable[..., str]
) -> None:
    sub = create_user()
    _signed_in(client, idp, sub)
    first = client.get("/api/me").json()["connected_at"]
    clock.advance(days=3)
    client.cookies.clear()

    _signed_in(client, idp, sub)

    assert client.get("/api/me").json()["previous_login_at"] == first


def test_user_unknown_to_jini_refused(client: TestClient, idp: FakeOidcProvider) -> None:
    response = _sign_in(client, idp, "zitadel-inconnu")

    assert response.status_code == 302
    assert response.headers["location"] == "/sign-in?error=1"
    assert COOKIE_SESSION not in _set_cookies(response)
    assert client.get("/api/me").status_code == 401


def test_disabled_user_refused(
    client: TestClient, idp: FakeOidcProvider, create_user: Callable[..., str]
) -> None:
    response = _sign_in(client, idp, create_user(status="disabled"))

    assert response.headers["location"] == "/sign-in?error=1"
    assert client.get("/api/me").status_code == 401


def test_callback_in_another_browser_refused(
    client: TestClient, application: Any, idp: FakeOidcProvider, create_user: Callable[..., str]
) -> None:
    """Connexion forcée (login CSRF) : un attaquant fait suivre à sa victime le retour de SA
    propre connexion. Sans le cookie posé au départ, le retour est refusé."""
    login_start = client.get("/api/auth/login")
    callback_params = idp.authorize(login_start.headers["location"], create_user())
    victim = TestClient(application, base_url=APP_URL, follow_redirects=False)

    response = victim.get("/api/auth/callback", params=callback_params)

    assert response.headers["location"] == "/sign-in?error=1"
    assert COOKIE_SESSION not in _set_cookies(response)


def test_replayed_callback_refused(
    client: TestClient, idp: FakeOidcProvider, create_user: Callable[..., str]
) -> None:
    login_start = client.get("/api/auth/login")
    callback_params = idp.authorize(login_start.headers["location"], create_user())
    first = client.get("/api/auth/callback", params=callback_params)
    assert first.headers["location"] == "/"
    client.cookies.clear()
    client.cookies.set(LOGIN_COOKIE, callback_params["state"])

    replayed = client.get("/api/auth/callback", params=callback_params)

    assert replayed.headers["location"] == "/sign-in?error=1"
    assert COOKIE_SESSION not in _set_cookies(replayed)


def test_expired_login_request_refused(
    client: TestClient, idp: FakeOidcProvider, clock: Clock, create_user: Callable[..., str]
) -> None:
    login_start = client.get("/api/auth/login")
    callback_params = idp.authorize(login_start.headers["location"], create_user())
    clock.advance(minutes=11)

    response = client.get("/api/auth/callback", params=callback_params)

    assert response.headers["location"] == "/sign-in?error=1"


def test_error_returned_by_zitadel(client: TestClient) -> None:
    login_start = client.get("/api/auth/login")
    state = parse_qs(urlsplit(login_start.headers["location"]).query)["state"][0]

    response = client.get("/api/auth/callback", params={"error": "access_denied", "state": state})

    assert response.headers["location"] == "/sign-in?error=1"


def test_an_unreachable_zitadel_never_shows_an_error_page_nor_keeps_a_session(
    application: Any, client: TestClient, idp: FakeOidcProvider, create_user: Callable[..., str]
) -> None:
    """Essais du 24/12/2026 : Jini redémarre pendant que Zitadel est en panne."""

    def down(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("injoignable")

    token = _signed_in(client, idp, create_user())
    old_cookie = client.cookies.get(COOKIE_SESSION)
    settings = application.state.settings
    application.state.oidc_provider = OidcProvider(settings, httpx.MockTransport(down))

    refused = client.get("/api/auth/login")
    assert refused.status_code == 302
    assert refused.headers["location"] == "/sign-in?error=1"

    # La déconnexion ferme la session de Jini quand même.
    left = client.post("/api/auth/logout", headers={"X-CSRF-Token": token})
    assert left.status_code == 200
    assert left.json()["logout_url"] == f"{APP_URL}/"
    client.cookies.set(COOKIE_SESSION, old_cookie or "")
    assert client.get("/api/me").status_code == 401


TAMPERINGS: dict[str, dict[str, Any]] = {
    "autre émetteur": {"claims": {"iss": "https://pirate.test"}},
    "autre destinataire": {"claims": {"aud": ["autre-client"], "azp": "autre-client"}},
    "expiré": {"claims": {"exp": int(time.time()) - 600, "iat": int(time.time()) - 900}},
    "émis dans le futur": {"claims": {"iat": int(time.time()) + 3600}},
    "autre nonce": {"claims": {"nonce": "nonce-rejoue"}},
    "sans sujet": {"claims": {"sub": ""}},
    "signé par une autre clé": {"key": other_key()},
    # Confusion d'algorithme : HS256 avec la clé publique du fournisseur comme secret.
    "algorithme symétrique": {"algorithm": "HS256"},
}


@pytest.mark.parametrize("tampering", TAMPERINGS, ids=list(TAMPERINGS))
def test_tampered_id_token_refused(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    tampering: str,
) -> None:
    response = _sign_in(client, idp, create_user(), **TAMPERINGS[tampering])

    assert response.headers["location"] == "/sign-in?error=1"
    assert COOKIE_SESSION not in _set_cookies(response)


# --- Session : CSRF, déconnexion, expiration ---


def test_valid_session_without_the_permission_gets_403(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Refus par défaut : une session valide n'ouvre que les routes dont elle a la permission."""
    _signed_in(client, idp, create_user())
    assert client.get("/api/me").status_code == 200

    monkeypatch.setattr("jini.identity.permissions.BASE_PERMISSIONS", frozenset())

    response = client.get("/api/me")
    assert response.status_code == 403
    assert set(response.json()) == {"detail"}


def test_logout_requires_csrf_token(
    client: TestClient, idp: FakeOidcProvider, create_user: Callable[..., str]
) -> None:
    token = _signed_in(client, idp, create_user())

    missing = client.post("/api/auth/logout")
    wrong = client.post("/api/auth/logout", headers={"X-CSRF-Token": "wrong"})

    assert missing.status_code == 403 and wrong.status_code == 403
    assert client.get("/api/me").status_code == 200
    assert token


def test_logout_ends_session_and_zitadel(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    migrator_engine: Engine,
) -> None:
    sub = create_user()
    token = _signed_in(client, idp, sub)
    old_cookie = client.cookies.get(COOKIE_SESSION)

    response = client.post("/api/auth/logout", headers={"X-CSRF-Token": token})

    assert response.status_code == 200
    exit_url = urlsplit(response.json()["logout_url"])
    assert (
        f"{exit_url.scheme}://{exit_url.netloc}{exit_url.path}" == f"{ISSUER}/oidc/v1/end_session"
    )
    q = {k: v[0] for k, v in parse_qs(exit_url.query).items()}
    assert set(q) == {"client_id", "post_logout_redirect_uri", "id_token_hint"}
    assert q["client_id"] == CLIENT_ID and q["post_logout_redirect_uri"] == f"{APP_URL}/"
    # L'ID token désigne la session Zitadel à fermer : c'est bien celui émis pour ce compte.
    assert jwt.decode(q["id_token_hint"], idp.key).claims["sub"] == sub
    assert "Max-Age=0" in _set_cookies(response)[COOKIE_SESSION]
    # Session terminée : l'ID token n'est plus gardé.
    with migrator_engine.connect() as connection:
        remaining = connection.execute(
            text(
                "SELECT s.id_token FROM jini.sessions s JOIN jini.users u ON u.id = s.user_id "
                "WHERE u.idp_subject = :sub"
            ),
            {"sub": sub},
        ).scalar_one()
    assert remaining is None
    # L'ancien cookie, même rejoué, n'ouvre plus rien.
    client.cookies.set(COOKIE_SESSION, old_cookie or "")
    assert client.get("/api/me").status_code == 401


def test_session_expires_after_8_hours_idle(
    client: TestClient, idp: FakeOidcProvider, clock: Clock, create_user: Callable[..., str]
) -> None:
    _signed_in(client, idp, create_user())
    clock.advance(minutes=3 * 60)
    assert client.get("/api/me").status_code == 200

    clock.advance(minutes=8 * 60 + 1)

    assert client.get("/api/me").status_code == 401
    # Terminée : même redevenue « récente », elle ne rouvre pas.
    clock.advance(minutes=-(8 * 60 + 1))
    assert client.get("/api/me").status_code == 401


def test_session_expires_12_hours_after_login_even_if_active(
    client: TestClient, idp: FakeOidcProvider, clock: Clock, create_user: Callable[..., str]
) -> None:
    _signed_in(client, idp, create_user())
    for _ in range(35):  # 35 fois 20 min = 11 h 40 d'activité continue
        clock.advance(minutes=20)
        assert client.get("/api/me").status_code == 200

    clock.advance(minutes=20)

    assert client.get("/api/me").status_code == 401


def test_user_disabled_after_login_loses_access(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    migrator_engine: Engine,
) -> None:
    sub = create_user()
    _signed_in(client, idp, sub)
    with migrator_engine.begin() as connection:
        connection.execute(
            text("UPDATE jini.users SET status = 'disabled' WHERE idp_subject = :sub"),
            {"sub": sub},
        )

    assert client.get("/api/me").status_code == 401


# --- Ce qui est stocké ---


def test_no_authentication_data_stored(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    migrator_engine: Engine,
) -> None:
    sub = create_user()
    _signed_in(client, idp, sub)
    cookie = client.cookies.get(COOKIE_SESSION) or ""

    with migrator_engine.connect() as connection:
        session = connection.execute(
            text(
                "SELECT s.token_hash, s.ip_address, s.user_agent, s.amr FROM jini.sessions s "
                "JOIN jini.users u ON u.id = s.user_id WHERE u.idp_subject = :sub"
            ),
            {"sub": sub},
        ).one()
        open_requests = connection.execute(
            text(
                "SELECT count(*) FROM jini.login_requests "
                "WHERE consumed_at IS NOT NULL AND (nonce IS NOT NULL OR code_verifier IS NOT NULL)"
            )
        ).scalar_one()

    # Seule l'empreinte du cookie est en base, jamais sa valeur.
    assert len(session.token_hash) == 32 and cookie.encode() != session.token_hash
    assert session.amr == ["pwd", "mfa", "otp"]
    # Une demande utilisée ne garde ni nonce ni vérificateur PKCE.
    assert open_requests == 0


def test_login_and_logout_are_recorded_in_the_audit_chain(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    migrator_engine: Engine,
    app_engine: Engine,
) -> None:
    sub = create_user()
    csrf_token = _signed_in(client, idp, sub)
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})

    with migrator_engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT e.action, e.resource_type, c.ip_address IS NOT NULL AS has_ip "
                "FROM jini.audit_events e "
                "LEFT JOIN jini.audit_event_contexts c ON c.event_id = e.id "
                "JOIN jini.users u ON u.id = e.actor_id "
                "WHERE e.chain = 'audit' AND u.idp_subject = :sub ORDER BY e.sequence"
            ),
            {"sub": sub},
        ).all()
    assert [(r.action, r.resource_type, r.has_ip) for r in rows] == [
        ("session.opened", "session", True),
        ("session.closed", "session", True),
    ]
    with app_engine.connect() as connection:
        assert verify_chain(connection, "audit").ok
