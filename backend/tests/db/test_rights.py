"""Droits = somme des qualités actives et des fonctions en cours, calculés à chaque requête
(RG-01, ticket #15). RG-02 (au moins une action effective) s'appliquera au lot 2 (ADR-0018).

Couture 1 : l'API HTTP contre un vrai PostgreSQL, avec le fournisseur OIDC simulé.
"""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import Engine, text

from jini.identity.permissions import Permission, requires
from jini.identity.roles import Capacity, Function

from .fake_oidc_provider import FakeOidcProvider
from .login_support import _signed_in


class Ok(BaseModel):
    ok: bool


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


@pytest.fixture
def decisions_client(application: Any) -> TestClient:
    """Routes de test protégées par des permissions de rôle."""

    @application.get("/api/test/decisions", response_model=Ok)
    def read(_s: Annotated[Any, requires(Permission.DECISIONS_READ)]) -> Ok:
        return Ok(ok=True)

    @application.get("/api/test/employees", response_model=Ok)
    def register(_s: Annotated[Any, requires(Permission.EMPLOYEES_REGISTER)]) -> Ok:
        return Ok(ok=True)

    return TestClient(application, base_url="https://jini.test", follow_redirects=False)


def test_rights_follow_current_functions(
    decisions_client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    assign: Callable[..., None],
) -> None:
    sub = create_user()
    _signed_in(decisions_client, idp, sub)
    assert decisions_client.get("/api/test/decisions").status_code == 403

    assign(sub, function=Function.FINANCE)

    # Calculé à chaque requête : la nouvelle fonction ouvre ses droits sans reconnexion.
    assert decisions_client.get("/api/test/decisions").status_code == 200
    assert decisions_client.get("/api/test/employees").status_code == 403


@pytest.mark.parametrize(
    ("started", "ended", "granted"),
    [
        (timedelta(days=-10), None, True),  # en cours
        (timedelta(days=-10), timedelta(days=-1), False),  # terminée
        (timedelta(days=2), None, False),  # pas encore commencée
        (timedelta(days=-10), timedelta(days=5), True),  # se termine plus tard
    ],
    ids=["en-cours", "terminee", "a-venir", "fin-future"],
)
def test_only_current_functions_count(
    decisions_client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    assign: Callable[..., None],
    started: timedelta,
    ended: timedelta | None,
    granted: bool,
) -> None:
    sub = create_user()
    assign(sub, function=Function.PRESIDENT, started=started, ended=ended)
    _signed_in(decisions_client, idp, sub)

    status = decisions_client.get("/api/test/decisions").status_code

    assert status == (200 if granted else 403)


def test_capacity_grants_its_rights_until_lot_2(
    decisions_client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    assign: Callable[..., None],
) -> None:
    """ADR-0018 : RG-02 (au moins une action effective) s'appliquera au lot 2."""
    sub = create_user()
    assign(sub, capacity=Capacity.FOUNDER)
    _signed_in(decisions_client, idp, sub)

    assert decisions_client.get("/api/test/decisions").status_code == 200


def test_external_shareholder_does_not_see_decisions(
    decisions_client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    assign: Callable[..., None],
) -> None:
    """ADR-0017, complément : l'associé extérieur ne voit pas le registre des décisions."""
    sub = create_user()
    assign(sub, capacity=Capacity.EXTERNAL_SHAREHOLDER)
    _signed_in(decisions_client, idp, sub)

    assert decisions_client.get("/api/test/decisions").status_code == 403


def test_tech_admin_has_no_business_rights(
    decisions_client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    assign: Callable[..., None],
) -> None:
    sub = create_user()
    assign(sub, function=Function.TECH_ADMIN)
    _signed_in(decisions_client, idp, sub)

    assert decisions_client.get("/api/test/employees").status_code == 200
    assert decisions_client.get("/api/test/decisions").status_code == 403


def test_my_account_shows_only_my_own_roles(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    assign: Callable[..., None],
) -> None:
    mine, other = create_user(), create_user()
    assign(mine, function=Function.FINANCE)
    assign(other, function=Function.PRESIDENT)
    assign(other, capacity=Capacity.FOUNDER)
    _signed_in(client, idp, mine)

    account = client.get("/api/me").json()

    assert account["functions"] == ["finance"]
    assert account["capacities"] == []
    assert "decisions.read" in account["permissions"]
    assert "employees.register" not in account["permissions"]
