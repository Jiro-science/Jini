"""Circuits réglables (porteur, 18/11/2026) : le Président règle qui valide et combien de
personnes ; le changement est tracé, et s'applique aussitôt. Noms inventés."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.identity.roles import Capacity

from .capital_support import Team, _act, _code, _propose, _register, _subscription


def _circuits(team: Team, sub: str) -> Any:
    client, _ = team.as_(sub)
    return client.get("/api/settings/circuits")


def _change(team: Team, sub: str, body: dict[str, Any]) -> Any:
    client, csrf = team.as_(sub)
    return client.post("/api/settings/circuits", json=body, headers=csrf)


def test_circuits_need_a_session(client: TestClient) -> None:
    assert client.get("/api/settings/circuits").status_code == 401
    assert client.post("/api/settings/circuits", json={}).status_code in (401, 403)


def test_defaults_are_the_spec_and_only_the_president_changes(team: Team) -> None:
    listed = _circuits(team, team.finance).json()
    assert {c["circuit"] for c in listed["circuits"]} == {"expense", "capital"}
    assert all(c["is_default"] for c in listed["circuits"])
    expense = next(c for c in listed["circuits"] if c["circuit"] == "expense")
    assert expense["steps"][1] == {
        "pools": ["president", "finance"],
        "count": 1,
        "above_threshold": True,
    }
    body = {
        "circuit": "capital",
        "steps": [{"pools": ["president"], "count": 1}, {"pools": ["founder"], "count": 1}],
        "rationale": "Un fondateur valide aussi chaque mouvement",
    }
    assert _change(team, team.finance, body).status_code == 403
    assert _change(team, team.employee, body).status_code == 403
    bad = _change(team, team.president, {**body, "steps": [{"pools": ["ami"], "count": 1}]})
    assert _code(bad) == "circuit_invalid"
    assert _change(team, team.president, {**body, "rationale": ""}).status_code == 422
    done = _change(team, team.president, body)
    assert done.status_code == 200, done.text
    assert done.json()["is_default"] is False


def test_a_movement_waits_for_every_required_validation(
    team: Team, app_engine: Engine, assign: Any, create_user: Any
) -> None:
    """Le Président vise, puis un second fondateur valide : alors seulement le délai s'ouvre."""
    other = create_user()
    assign(other, capacity=Capacity.FOUNDER)
    body = {
        "circuit": "capital",
        "steps": [{"pools": ["president"], "count": 1}, {"pools": ["founder"], "count": 1}],
        "rationale": "Un fondateur valide aussi chaque mouvement",
    }
    assert _change(team, team.president, body).status_code == 200
    shareholder = _register(team, app_engine, team.associate, "external_shareholder")
    movement = _propose(team, _subscription(shareholder)).json()["id"]
    first = _act(team, team.president, movement, "validate")
    assert first.status_code == 200 and first.json()["status"] == "proposed"  # un visa
    # Le Président ne vise pas deux fois ; un fondateur termine.
    assert _act(team, team.president, movement, "validate").status_code == 403
    second = _act(team, other, movement, "validate")
    assert second.status_code == 200 and second.json()["status"] == "validated"
    with app_engine.connect() as c:
        kinds = (
            c.execute(
                text(
                    "SELECT kind FROM jini.capital_movement_events WHERE movement_id = :m "
                    "ORDER BY occurred_at"
                ),
                {"m": movement},
            )
            .scalars()
            .all()
        )
        audited = c.execute(
            text("SELECT count(*) FROM jini.audit_events WHERE action = 'circuit.changed'")
        ).scalar_one()
    assert kinds == ["endorsed", "validated"]
    assert audited >= 1


def test_the_rules_are_append_only(team: Team, app_engine: Engine) -> None:
    body = {
        "circuit": "expense",
        "steps": [{"pools": ["finance"], "count": 2}],
        "rationale": "Deux personnes de la finance valident toute dépense",
    }
    assert _change(team, team.president, body).status_code == 200
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.circuit_rule_changes SET config = '{}'",
            "DELETE FROM jini.circuit_rule_changes",
        ):
            try:
                c.execute(text(statement))
            except Exception as error:
                assert "permission denied" in str(error)
                c.rollback()
            else:
                raise AssertionError(statement)
