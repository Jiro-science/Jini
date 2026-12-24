"""Passkey exigée pour les rôles sensibles et ré-authentification récente des actions sensibles
(D25, ADR-0014, ADR-0019, ticket #15).

Valeurs réelles de `amr` relevées dans Zitadel (ADR-0019) :
- passkey seule : ["user", "mfa"] ; mot de passe puis passkey : ["pwd", "user", "mfa"] ;
- mot de passe et TOTP : ["pwd", "otp", "mfa"] (ADR-0012).

Couture 1 : l'API HTTP contre un vrai PostgreSQL, avec le fournisseur OIDC simulé.
"""

import time
from collections.abc import Callable
from typing import Annotated, Any

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from jini.identity.permissions import Permission, requires
from jini.identity.roles import Capacity, Function

from .fake_oidc_provider import FakeOidcProvider
from .login_support import Clock, _signed_in

PASSKEY = ["user", "mfa"]
PASSWORD_AND_PASSKEY = ["pwd", "user", "mfa"]
PASSWORD_AND_TOTP = ["pwd", "otp", "mfa"]
PASSWORD_ONLY = ["pwd"]


class Ok(BaseModel):
    ok: bool


@pytest.fixture
def guarded_client(application: Any) -> TestClient:
    """Routes de test : une action de rôle, une action sensible (ré-authentification)."""

    @application.get("/api/test/decisions", response_model=Ok)
    def read(_s: Annotated[Any, requires(Permission.DECISIONS_READ)]) -> Ok:
        return Ok(ok=True)

    @application.get("/api/test/employees", response_model=Ok)
    def register(_s: Annotated[Any, requires(Permission.EMPLOYEES_REGISTER)]) -> Ok:
        return Ok(ok=True)

    @application.get("/api/test/sensitive", response_model=Ok)
    def sensitive(
        _s: Annotated[Any, requires(Permission.DECISIONS_RECORD, recent_auth=True)],
    ) -> Ok:
        return Ok(ok=True)

    return TestClient(application, base_url="https://jini.test", follow_redirects=False)


def _code(response: Any) -> str | None:
    detail = response.json().get("detail")
    return detail.get("code") if isinstance(detail, dict) else None


# --- Passkey exigée pour les rôles sensibles (D25) ---

SENSITIVE_ROLES = [
    ({"function": Function.PRESIDENT}, "/api/test/decisions"),
    ({"function": Function.FINANCE}, "/api/test/decisions"),
    ({"capacity": Capacity.FOUNDER}, "/api/test/decisions"),
    ({"function": Function.TECH_ADMIN}, "/api/test/employees"),
]
SENSITIVE_IDS = ["president", "finance", "fondateur", "admin-technique"]


@pytest.mark.parametrize(("role", "route"), SENSITIVE_ROLES, ids=SENSITIVE_IDS)
@pytest.mark.parametrize(
    ("amr", "granted"),
    [
        (PASSKEY, True),
        (PASSWORD_AND_PASSKEY, True),
        (PASSWORD_AND_TOTP, False),
        (PASSWORD_ONLY, False),
        ([], False),
    ],
    ids=["passkey", "mot-de-passe-et-passkey", "totp", "mot-de-passe-seul", "amr-absent"],
)
def test_sensitive_role_requires_passkey(
    guarded_client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    assign: Callable[..., None],
    role: dict[str, Any],
    route: str,
    amr: list[str],
    granted: bool,
) -> None:
    sub = create_user()
    assign(sub, **role)
    _signed_in(guarded_client, idp, sub, claims={"amr": amr})

    response = guarded_client.get(route)

    if granted:
        assert response.status_code == 200
    else:
        assert response.status_code == 403
        assert _code(response) == "passkey_required"


def test_sensitive_role_without_passkey_keeps_only_own_account(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    assign: Callable[..., None],
) -> None:
    sub = create_user()
    assign(sub, function=Function.PRESIDENT)
    _signed_in(client, idp, sub, claims={"amr": PASSWORD_AND_TOTP})

    account = client.get("/api/me").json()

    assert account["passkey_required"] is True
    # Permissions de base seulement : son compte, sa session, l'annuaire (#20) et la page de
    # l'initialisation (filtrée par `policies`, ADR-0022).
    assert sorted(account["permissions"]) == [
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
    # La fonction reste affichée : la personne sait pourquoi une passkey lui est demandée.
    assert account["functions"] == ["president"]


def test_non_sensitive_account_signs_in_with_totp(
    client: TestClient, idp: FakeOidcProvider, create_user: Callable[..., str]
) -> None:
    """ADR-0014 : un compte non sensible se connecte avec le TOTP de secours."""
    sub = create_user()
    _signed_in(client, idp, sub, claims={"amr": PASSWORD_AND_TOTP})

    account = client.get("/api/me")

    assert account.status_code == 200
    assert account.json()["passkey_required"] is False


def test_role_given_during_session_requires_passkey_at_next_request(
    guarded_client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    assign: Callable[..., None],
) -> None:
    sub = create_user()
    _signed_in(guarded_client, idp, sub, claims={"amr": PASSWORD_AND_TOTP})

    assign(sub, function=Function.FINANCE)
    response = guarded_client.get("/api/test/decisions")

    assert response.status_code == 403
    assert _code(response) == "passkey_required"


def test_role_without_permission_stays_forbidden_with_passkey(
    guarded_client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    assign: Callable[..., None],
) -> None:
    """La passkey ne donne aucun droit : la finance n'inscrit pas d'employé."""
    sub = create_user()
    assign(sub, function=Function.FINANCE)
    _signed_in(guarded_client, idp, sub, claims={"amr": PASSKEY})

    response = guarded_client.get("/api/test/employees")

    assert response.status_code == 403
    assert _code(response) is None


# --- Ré-authentification récente avec second facteur (SPEC §7.2 : 15 minutes) ---


@pytest.fixture
def president(
    guarded_client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    assign: Callable[..., None],
) -> str:
    sub = create_user()
    assign(sub, function=Function.PRESIDENT)
    return sub


@pytest.mark.parametrize(
    ("minutes_later", "granted"),
    [(0, True), (14.9, True), (15.1, False), (30, False)],
    ids=["tout-de-suite", "avant-15-minutes", "apres-15-minutes", "bien-apres"],
)
def test_sensitive_action_requires_recent_authentication(
    guarded_client: TestClient,
    idp: FakeOidcProvider,
    clock: Clock,
    president: str,
    minutes_later: float,
    granted: bool,
) -> None:
    _signed_in(
        guarded_client,
        idp,
        president,
        claims={"amr": PASSKEY, "auth_time": int(clock.now.timestamp())},
    )
    clock.advance(minutes=minutes_later)

    response = guarded_client.get("/api/test/sensitive")

    if granted:
        assert response.status_code == 200
    else:
        assert response.status_code == 403
        assert _code(response) == "reauthentication_required"


@pytest.mark.parametrize(
    "claims",
    [
        {"amr": ["user"]},  # présence sans second facteur
        {"auth_time": None},  # heure d'authentification absente
        {"auth_time": int(time.time()) + 3600},  # dans le futur : refusée
    ],
    ids=["sans-mfa", "auth-time-absent", "auth-time-futur"],
)
def test_sensitive_action_refused_without_second_factor_or_time(
    guarded_client: TestClient,
    idp: FakeOidcProvider,
    clock: Clock,
    president: str,
    claims: dict[str, Any],
) -> None:
    base: dict[str, Any] = {"amr": PASSKEY, "auth_time": int(clock.now.timestamp())}
    _signed_in(guarded_client, idp, president, claims=base | claims)

    response = guarded_client.get("/api/test/sensitive")

    assert response.status_code == 403
    assert _code(response) == "reauthentication_required"


def test_reauthentication_opens_sensitive_action_again(
    guarded_client: TestClient,
    idp: FakeOidcProvider,
    clock: Clock,
    president: str,
) -> None:
    _signed_in(
        guarded_client,
        idp,
        president,
        claims={"amr": PASSKEY, "auth_time": int(clock.now.timestamp())},
    )
    clock.advance(minutes=16)
    assert guarded_client.get("/api/test/sensitive").status_code == 403

    _signed_in(
        guarded_client,
        idp,
        president,
        claims={"amr": PASSKEY, "auth_time": int(clock.now.timestamp())},
    )

    assert guarded_client.get("/api/test/sensitive").status_code == 200


def test_sensitive_action_refused_without_session(guarded_client: TestClient) -> None:
    assert guarded_client.get("/api/test/sensitive").status_code == 401
