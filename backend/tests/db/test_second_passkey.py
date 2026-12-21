"""Seconde passkey des rôles sensibles (D19, ADR-0023, #16 3e partie).

Le nombre de passkeys est relevé dans Zitadel (faux registre ici) à la connexion et à la
demande de la personne. Un rôle sensible qui en a moins de deux, ou dont le nombre est inconnu,
ne garde que les permissions de base. Lien vers la page d'ajout de Zitadel : pour soi seulement.
"""

from typing import Any
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.identity.roles import Capacity, Function

from .fake_oidc_provider import ISSUER, FakeOidcProvider
from .login_support import FakePasskeys, _signed_in

PASSKEY = {"amr": ["user", "mfa"]}
BASE = [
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


def _manage_departments(client: TestClient, csrf: str) -> Any:
    """Route réservée au Président ; corps vide : 422 si la permission passe, rien n'est créé."""
    return client.post("/api/departments", json={}, headers={"X-CSRF-Token": csrf})


def _code(response: Any) -> str | None:
    detail = response.json().get("detail")
    return detail.get("code") if isinstance(detail, dict) else None


def test_sensitive_role_without_a_counted_passkey_keeps_base_permissions(
    client: TestClient,
    idp: FakeOidcProvider,
    passkeys: FakePasskeys,
    create_user: Any,
    assign: Any,
) -> None:
    sub = create_user()
    assign(sub, function=Function.PRESIDENT)
    # Passkey retirée de Zitadel depuis la connexion : plus aucune enregistrée.
    passkeys.counts[sub] = 0
    csrf = _signed_in(client, idp, sub, claims=PASSKEY)

    account = client.get("/api/me").json()
    assert account["passkey_count"] == 0
    assert account["second_passkey_required"] is True
    assert account["passkey_required"] is False
    assert account["permissions"] == BASE
    refused = _manage_departments(client, csrf)
    assert refused.status_code == 403 and _code(refused) == "second_passkey_required"


def test_sensitive_role_with_one_passkey_has_its_rights(
    client: TestClient, idp: FakeOidcProvider, create_user: Any, assign: Any
) -> None:
    sub = create_user()
    assign(sub, function=Function.PRESIDENT)
    csrf = _signed_in(client, idp, sub, claims=PASSKEY)

    assert client.get("/api/me").json()["second_passkey_required"] is False
    assert _manage_departments(client, csrf).status_code == 422


def test_unknown_count_keeps_a_sensitive_role_pending(
    client: TestClient,
    idp: FakeOidcProvider,
    passkeys: FakePasskeys,
    create_user: Any,
    assign: Any,
) -> None:
    """Zitadel injoignable à la connexion : refus par défaut, jamais l'inverse."""
    sub = create_user()
    assign(sub, capacity=Capacity.FOUNDER)
    passkeys.broken = True
    _signed_in(client, idp, sub, claims=PASSKEY)

    account = client.get("/api/me").json()
    assert account["passkey_count"] is None
    assert account["second_passkey_required"] is True
    assert account["permissions"] == BASE


def test_non_sensitive_role_is_not_restricted(
    client: TestClient,
    idp: FakeOidcProvider,
    passkeys: FakePasskeys,
    create_user: Any,
    assign: Any,
) -> None:
    sub = create_user()
    assign(sub, function=Function.EMPLOYEE)
    passkeys.counts[sub] = 0
    _signed_in(client, idp, sub, claims={"amr": ["pwd", "otp", "mfa"]})

    account = client.get("/api/me").json()
    assert account["passkey_count"] == 0
    assert account["second_passkey_required"] is False


def test_refresh_opens_rights_once_the_passkey_is_counted(
    client: TestClient,
    idp: FakeOidcProvider,
    passkeys: FakePasskeys,
    create_user: Any,
    assign: Any,
    migrator_engine: Engine,
) -> None:
    sub = create_user()
    assign(sub, function=Function.PRESIDENT)
    passkeys.counts[sub] = 0
    csrf = _signed_in(client, idp, sub, claims=PASSKEY)

    # Sans jeton CSRF : refusé, rien n'est relevé.
    calls = passkeys.calls
    assert client.post("/api/me/passkeys/refresh").status_code == 403
    assert passkeys.calls == calls

    passkeys.counts[sub] = 1
    refreshed = client.post("/api/me/passkeys/refresh", headers={"X-CSRF-Token": csrf})
    assert refreshed.status_code == 200
    assert refreshed.json()["second_passkey_required"] is False
    assert "departments.manage" in refreshed.json()["permissions"]
    # Gardé sur la session : la requête suivante a ses droits.
    assert _manage_departments(client, csrf).status_code == 422

    with migrator_engine.connect() as connection:
        events = connection.execute(
            text(
                "SELECT e.before, e.after FROM jini.audit_events e "
                "JOIN jini.sessions s ON s.id = e.resource_id "
                "JOIN jini.users u ON u.id = s.user_id "
                "WHERE u.idp_subject = :sub AND e.action = 'session.passkeys_counted'"
            ),
            {"sub": sub},
        ).all()
    assert [(dict(b), dict(a)) for b, a in events] == [({"passkey_count": 0}, {"passkey_count": 1})]


def test_refresh_recovers_from_an_unknown_count(
    client: TestClient,
    idp: FakeOidcProvider,
    passkeys: FakePasskeys,
    create_user: Any,
    assign: Any,
    migrator_engine: Engine,
) -> None:
    """Zitadel injoignable à la connexion, revenu ensuite : la vérification ouvre les droits."""
    sub = create_user()
    assign(sub, capacity=Capacity.FOUNDER)
    passkeys.broken = True
    csrf = _signed_in(client, idp, sub, claims=PASSKEY)
    passkeys.broken = False

    refreshed = client.post("/api/me/passkeys/refresh", headers={"X-CSRF-Token": csrf})
    assert refreshed.status_code == 200
    assert refreshed.json()["passkey_count"] == 2
    assert refreshed.json()["second_passkey_required"] is False
    with migrator_engine.connect() as connection:
        before, after = connection.execute(
            text(
                "SELECT e.before, e.after FROM jini.audit_events e "
                "JOIN jini.sessions s ON s.id = e.resource_id "
                "JOIN jini.users u ON u.id = s.user_id "
                "WHERE u.idp_subject = :sub AND e.action = 'session.passkeys_counted'"
            ),
            {"sub": sub},
        ).one()
    assert (before, after) == ({"passkey_count": None}, {"passkey_count": 2})


def test_setup_redirects_to_zitadel_for_oneself_only(
    client: TestClient, idp: FakeOidcProvider, create_user: Any
) -> None:
    sub = create_user()
    _signed_in(client, idp, sub, claims=PASSKEY)

    response = client.get("/api/me/passkeys/setup")
    assert response.status_code == 302
    target = urlsplit(response.headers["location"])
    assert f"{target.scheme}://{target.netloc}" == ISSUER.rstrip("/")
    assert target.path == "/ui/v2/login/passkey/set"
    # Aucun paramètre accepté de la requête : l'identifiant est celui de la session.
    assert parse_qs(target.query) == {"loginName": [f"{sub}@example.org"]}
    other = client.get("/api/me/passkeys/setup", params={"loginName": "autre@example.org"})
    assert parse_qs(urlsplit(other.headers["location"]).query)["loginName"] == [
        f"{sub}@example.org"
    ]


def test_setup_unavailable_when_zitadel_fails(
    client: TestClient, idp: FakeOidcProvider, passkeys: FakePasskeys, create_user: Any
) -> None:
    sub = create_user()
    _signed_in(client, idp, sub, claims=PASSKEY)
    passkeys.broken = True

    response = client.get("/api/me/passkeys/setup")
    assert response.status_code == 503 and _code(response) == "passkey_setup_unavailable"


def test_passkey_routes_refuse_unauthenticated_access(client: TestClient) -> None:
    assert client.get("/api/me/passkeys/setup").status_code == 401
    assert client.post("/api/me/passkeys/refresh").status_code == 401


def test_refresh_is_rate_limited(
    client: TestClient, idp: FakeOidcProvider, passkeys: FakePasskeys, create_user: Any
) -> None:
    """Passe d'attaque : chaque relevé interroge Zitadel ; il est limité par adresse."""
    sub = create_user()
    csrf = _signed_in(client, idp, sub, claims=PASSKEY)
    statuses = [
        client.post("/api/me/passkeys/refresh", headers={"X-CSRF-Token": csrf}).status_code
        for _ in range(12)
    ]
    assert statuses[:10] == [200] * 10
    assert statuses[10:] == [429, 429]
