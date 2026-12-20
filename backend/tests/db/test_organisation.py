"""Pôles, annuaire et organigramme (ticket #20).

Couture 1 : l'API HTTP contre un vrai PostgreSQL, avec le fournisseur OIDC simulé.
"""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.audit.verify import verify_chain

from .fake_oidc_provider import FakeOidcProvider
from .login_support import _sign_in

# Rôles sensibles : passkey exigée (D25) ; les tests se connectent avec elle.
PASSKEY = {"amr": ["user", "mfa"]}


def _signed_in(client: TestClient, idp: FakeOidcProvider, sub: str) -> dict[str, str]:
    response = _sign_in(client, idp, sub, claims=PASSKEY)
    assert response.status_code == 302
    return {"X-CSRF-Token": client.get("/api/auth/session").json()["csrf_token"]}


@pytest.fixture
def people(migrator_engine: Engine) -> Iterator[Callable[..., uuid.UUID]]:
    """Fiche et fonctions d'une personne (comme l'initialisation et l'inscription, #16, #19)."""
    users: list[uuid.UUID] = []

    def make(
        sub: str,
        given: str = "Awa",
        family: str = "Ndong",
        email: str | None = "awa@example.test",
        functions: tuple[tuple[str, uuid.UUID | None], ...] = (),
    ) -> uuid.UUID:
        with migrator_engine.begin() as connection:
            user_id: uuid.UUID = connection.execute(
                text("SELECT id FROM jini.users WHERE idp_subject = :sub"), {"sub": sub}
            ).scalar_one()
            connection.execute(
                text(
                    "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                    "VALUES (:id, :given, :family, :email)"
                ),
                {"id": user_id, "given": given, "family": family, "email": email},
            )
            for function, department in functions:
                connection.execute(
                    text(
                        "INSERT INTO jini.function_assignments "
                        "(user_id, function, department_id, started_at) "
                        "VALUES (:id, :function, :department, :started)"
                    ),
                    {
                        "id": user_id,
                        "function": function,
                        "department": department,
                        "started": datetime.now(UTC) - timedelta(days=1),
                    },
                )
        users.append(user_id)
        return user_id

    yield make
    with migrator_engine.begin() as connection:
        for user_id in users:
            connection.execute(
                text("DELETE FROM jini.function_assignments WHERE user_id = :id"), {"id": user_id}
            )


@pytest.fixture
def president(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    people: Callable[..., uuid.UUID],
) -> dict[str, str]:
    sub = create_user()
    people(sub, given="Paul", family="Mba", functions=(("president", None),))
    return _signed_in(client, idp, sub)


def _name() -> str:
    return f"Pôle {uuid.uuid4().hex[:8]}"


def _create(client: TestClient, csrf: dict[str, str], name: str) -> Any:
    return client.post(
        "/api/departments", json={"name": name, "rationale": "Organisation"}, headers=csrf
    )


def test_routes_refuse_unauthenticated_access(client: TestClient) -> None:
    some_id = uuid.uuid4()
    assert client.get("/api/departments").status_code == 401
    assert client.get("/api/directory").status_code == 401
    assert client.post("/api/departments", json={}).status_code in (401, 403)
    assert client.patch(f"/api/departments/{some_id}", json={}).status_code in (401, 403)


def test_president_creates_a_department_with_audited_rationale(
    client: TestClient, president: dict[str, str], migrator_engine: Engine
) -> None:
    name = _name()

    response = _create(client, president, name)

    assert response.status_code == 201
    created = response.json()
    assert created["active"] is True
    assert created["id"] in {d["id"] for d in client.get("/api/departments").json()["departments"]}
    with migrator_engine.connect() as connection:
        event = connection.execute(
            text(
                "SELECT action, rationale FROM jini.audit_events "
                "WHERE resource_id = :id ORDER BY sequence"
            ),
            {"id": created["id"]},
        ).one()
        assert verify_chain(connection, "audit").ok
    assert event.action == "department.created"
    assert event.rationale == "Organisation"


@pytest.mark.parametrize("function", [None, "finance", "employee", "tech_admin", "department_head"])
def test_only_the_president_manages_departments(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Callable[..., str],
    people: Callable[..., uuid.UUID],
    function: str | None,
) -> None:
    sub = create_user()
    people(sub, functions=((function, None),) if function else ())
    csrf = _signed_in(client, idp, sub)

    assert _create(client, csrf, _name()).status_code == 403
    assert client.get("/api/departments").status_code == 200


def test_rationale_is_required(client: TestClient, president: dict[str, str]) -> None:
    response = client.post("/api/departments", json={"name": _name()}, headers=president)

    assert response.status_code == 422


def test_csrf_token_is_required(client: TestClient, president: dict[str, str]) -> None:
    response = client.post("/api/departments", json={"name": _name(), "rationale": "Test"})

    assert response.status_code == 403


def test_two_active_departments_cannot_share_a_name(
    client: TestClient, president: dict[str, str]
) -> None:
    name = _name()
    assert _create(client, president, name).status_code == 201

    duplicate = _create(client, president, name.upper())

    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "department_name_taken"


def test_rename_and_deactivate_are_audited(
    client: TestClient, president: dict[str, str], migrator_engine: Engine
) -> None:
    department = _create(client, president, _name()).json()
    url = f"/api/departments/{department['id']}"

    renamed = client.patch(url, json={"name": _name(), "rationale": "Clarté"}, headers=president)
    disabled = client.patch(url, json={"active": False, "rationale": "Fusion"}, headers=president)

    assert renamed.status_code == 200 and disabled.status_code == 200
    assert disabled.json()["active"] is False
    assert renamed.json()["code"] == department["code"]  # code fixe
    with migrator_engine.connect() as connection:
        actions = connection.execute(
            text(
                "SELECT action, before, after FROM jini.audit_events "
                "WHERE resource_id = :id ORDER BY sequence"
            ),
            {"id": department["id"]},
        ).all()
    assert [a.action for a in actions] == [
        "department.created",
        "department.renamed",
        "department.status_changed",
    ]
    assert actions[2].before == {"active": True} and actions[2].after == {"active": False}


def test_department_with_current_functions_cannot_be_deactivated(
    client: TestClient,
    president: dict[str, str],
    create_user: Callable[..., str],
    people: Callable[..., uuid.UUID],
) -> None:
    department = _create(client, president, _name()).json()
    people(create_user(), functions=(("employee", uuid.UUID(department["id"])),))

    response = client.patch(
        f"/api/departments/{department['id']}",
        json={"active": False, "rationale": "Fusion"},
        headers=president,
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "department_in_use"


def test_unknown_department_is_not_found(client: TestClient, president: dict[str, str]) -> None:
    response = client.patch(
        f"/api/departments/{uuid.uuid4()}",
        json={"active": False, "rationale": "x" * 5},
        headers=president,
    )

    assert response.status_code == 404


def test_directory_shows_only_names_and_current_functions(
    client: TestClient,
    idp: FakeOidcProvider,
    president: dict[str, str],
    create_user: Callable[..., str],
    people: Callable[..., uuid.UUID],
) -> None:
    department = uuid.UUID(_create(client, president, _name()).json()["id"])
    colleague = people(create_user(), functions=(("employee", department),))
    disabled = people(create_user(status="disabled"), given="Ancien", family="Compte")
    reader = create_user()
    people(reader, given="Lina", family="Obame")
    _signed_in(client, idp, reader)

    entries = {e["user_id"]: e for e in client.get("/api/directory").json()["people"]}

    assert str(disabled) not in entries
    entry = entries[str(colleague)]
    # Réponse filtrée : ni adresse mail, ni qualités, ni autre champ.
    assert set(entry) == {"user_id", "given_name", "family_name", "functions", "photo"}
    assert entry["functions"] == [{"function": "employee", "department_id": str(department)}]
