"""Connexion de test : fournisseur OIDC simulé, horloge, application et comptes Jini.

Fixtures partagées par les tests de connexion et de droits (enregistrées dans conftest.py) et
fonctions d'aide au parcours de connexion.
"""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.config import Settings
from jini.identity.oidc import OidcProvider
from jini.identity.roles import Capacity, Function
from jini.identity.zitadel_config import ZitadelConfigError
from jini.mail.variables import InvitationCode
from jini.main import create_app

from .fake_oidc_provider import CLIENT_ID, CLIENT_SECRET, ISSUER, FakeOidcProvider

APP_URL = "https://jini.test"
COOKIE_SESSION = "__Host-jini_session"
LOGIN_COOKIE = "__Host-jini_login"


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **duration: float) -> None:
        self.now += timedelta(**duration)


class FakePasskeys:
    """Faux registre des passkeys de Zitadel : deux par personne sauf mention, pannes au choix."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.created = {}
        self.deactivated = []
        self.broken = False
        self.calls = 0

    def passkey_count(self, subject: str) -> int:
        self.calls += 1
        if self.broken:
            raise ZitadelConfigError("POST passkeys", 500, "TEST")
        return self.counts.get(subject, 2)

    def login_name(self, subject: str) -> str:
        if self.broken:
            raise ZitadelConfigError("GET user", 500, "TEST")
        return f"{subject}@example.org"

    # Comptes (invitation d'un actionnaire, départ #24) : faux annuaire Zitadel.
    created: dict[str, str]
    deactivated: list[str]

    def ensure_person(self, given_name: str, family_name: str, email: str) -> str:
        return self.created.setdefault(email, str(10**17 + len(self.created) + 1))

    def is_activated(self, subject: str) -> bool:
        return False

    def invitation_code(self, subject: str) -> InvitationCode:
        return InvitationCode("123456")

    def deactivate(self, subject: str) -> None:
        if self.broken:
            raise ZitadelConfigError("POST deactivate", 500, "TEST")
        self.deactivated.append(subject)


@pytest.fixture
def passkeys() -> FakePasskeys:
    return FakePasskeys()


@pytest.fixture
def idp() -> FakeOidcProvider:
    return FakeOidcProvider()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def application(
    settings: Settings,
    migrated_db: None,
    idp: FakeOidcProvider,
    clock: Clock,
    passkeys: FakePasskeys,
    tmp_path: Path,
) -> Iterator[Any]:
    secret_file = tmp_path / "client_secret"
    secret_file.write_text(CLIENT_SECRET + "\n", encoding="utf-8")
    app_settings = settings.model_copy(
        update={
            "app_url": APP_URL,
            "oidc_issuer": ISSUER,
            "oidc_client_id": CLIENT_ID,
            "oidc_client_secret_file": secret_file,
        }
    )
    app = create_app(
        app_settings,
        oidc_provider=OidcProvider(app_settings, transport=idp.transport()),
        passkey_registry=passkeys,
    )
    app.state.clock = clock
    app.state.account_directory = passkeys
    yield app
    engine = getattr(app.state, "engine", None)
    if engine is not None:
        engine.dispose()


@pytest.fixture
def client(application: Any) -> TestClient:
    return TestClient(application, base_url=APP_URL, follow_redirects=False)


@pytest.fixture
def create_user(migrator_engine: Engine) -> Iterator[Callable[..., str]]:
    """Crée un compte Jini (comme le feront l'initialisation et l'inscription) ; nettoyé ensuite
    par le rôle des migrations, l'application n'ayant pas le droit de supprimer."""
    created_subs: list[str] = []

    def make(status: str = "active") -> str:
        sub = f"zitadel-{uuid.uuid4().hex}"
        with migrator_engine.begin() as connection:
            connection.execute(
                text("INSERT INTO jini.users (idp_subject, status) VALUES (:sub, :status)"),
                {"sub": sub, "status": status},
            )
        created_subs.append(sub)
        return sub

    yield make
    with migrator_engine.begin() as connection:
        for sub in created_subs:
            connection.execute(
                text(
                    "DELETE FROM jini.sessions WHERE user_id IN "
                    "(SELECT id FROM jini.users WHERE idp_subject = :sub)"
                ),
                {"sub": sub},
            )
            connection.execute(
                text(
                    "DELETE FROM jini.person_profiles WHERE user_id IN "
                    "(SELECT id FROM jini.users WHERE idp_subject = :sub)"
                ),
                {"sub": sub},
            )
            connection.execute(
                text("DELETE FROM jini.users WHERE idp_subject = :sub"), {"sub": sub}
            )


def _set_cookies(response: Any) -> dict[str, str]:
    """En-têtes Set-Cookie bruts, par nom de cookie (pour vérifier leurs attributs)."""
    cookies_set = {}
    for header in response.headers.get_list("set-cookie"):
        name = header.split("=", 1)[0]
        cookies_set[name] = header
    return cookies_set


def _sign_in(client: TestClient, idp: FakeOidcProvider, sub: str, **authorization: Any) -> Any:
    """Parcours complet : Jini → Zitadel (simulé) → retour vers Jini ; renvoie le retour."""
    login_start = client.get("/api/auth/login")
    assert login_start.status_code == 302
    callback_params = idp.authorize(login_start.headers["location"], sub, **authorization)
    return client.get("/api/auth/callback", params=callback_params)


def _signed_in(client: TestClient, idp: FakeOidcProvider, sub: str, **authorization: Any) -> str:
    response = _sign_in(client, idp, sub, **authorization)
    assert response.status_code == 302 and response.headers["location"] == "/account"
    session = client.get("/api/auth/session")
    assert session.status_code == 200
    csrf_token: str = session.json()["csrf_token"]
    return csrf_token


@pytest.fixture
def assign(migrator_engine: Engine) -> Iterator[Callable[..., None]]:
    """Donne une fonction ou une qualité, datée (comme le fera une décision, #17)."""
    created: list[uuid.UUID] = []

    def give(
        sub: str,
        *,
        function: Function | None = None,
        capacity: Capacity | None = None,
        started: timedelta = timedelta(days=-1),
        ended: timedelta | None = None,
    ) -> None:
        now = datetime.now(UTC)
        table, column, value = (
            ("function_assignments", "function", function)
            if function
            else ("capacity_assignments", "capacity", capacity)
        )
        with migrator_engine.begin() as connection:
            row_id = connection.execute(
                text(
                    f"INSERT INTO jini.{table} (user_id, {column}, started_at, ended_at) "  # noqa: S608 (noms de table et colonne fixes)
                    "SELECT id, :value, :started, :ended FROM jini.users WHERE idp_subject = :sub "
                    "RETURNING id"
                ),
                {
                    "value": str(value),
                    "started": now + started,
                    "ended": now + ended if ended is not None else None,
                    "sub": sub,
                },
            ).scalar_one()
        created.append(row_id)

    yield give
    with migrator_engine.begin() as connection:
        for row_id in created:
            connection.execute(
                text("DELETE FROM jini.function_assignments WHERE id = :id"), {"id": row_id}
            )
            connection.execute(
                text("DELETE FROM jini.capacity_assignments WHERE id = :id"), {"id": row_id}
            )
