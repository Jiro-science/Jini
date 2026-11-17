"""Registre des décisions minimal (#17, ADR-0017) et son effet sur le capital (§5.2)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from jini.capital.service import make_effective, objection_period

from .capital_support import Team, _act, _code, _propose, _register, _subscription, _view


def _suspended(team: Team, app_engine: Engine) -> str:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    movement = str(_propose(team, _subscription(associate)).json()["id"])
    _act(team, team.president, movement, "validate")
    assert (
        _act(team, team.founder, movement, "oppose", "Prix contestable").json()["status"]
        == "suspended"
    )
    return movement


def _decide(team: Team, sub: str, **extra: Any) -> Any:
    client, csrf = team.as_(sub)
    body = {
        "decided_on": "2026-11-16",
        "title": "Assemblée",
        "summary": "Décision de l'assemblée",
        **extra,
    }
    return client.post("/api/decisions", json=body, headers=csrf)


def _status(team: Team, movement: str) -> str:
    return next(
        m["status"] for m in _view(team, team.president).json()["movements"] if m["id"] == movement
    )


def test_routes_refuse_unauthenticated_access(client: TestClient) -> None:
    assert client.get("/api/decisions").status_code == 401
    assert client.post("/api/decisions", json={}).status_code == 401


def test_president_lifts_a_suspension(team: Team, app_engine: Engine, settings: Any) -> None:
    movement = _suspended(team, app_engine)
    lifted = _decide(team, team.president, capital_movement_id=movement, capital_outcome="lift")
    assert lifted.status_code == 201 and lifted.json()["effective"] is True
    assert _status(team, movement) == "validated"
    period = objection_period(settings.capital_objection_days)
    make_effective(app_engine, team.clock.now + period, period)
    assert _status(team, movement) == "effective"


def test_finance_records_and_president_confirms_a_cancellation(
    team: Team, app_engine: Engine
) -> None:
    movement = _suspended(team, app_engine)
    recorded = _decide(team, team.finance, capital_movement_id=movement, capital_outcome="cancel")
    assert recorded.status_code == 201 and recorded.json()["effective"] is False
    assert _status(team, movement) == "suspended"
    decision = recorded.json()["id"]
    client, csrf = team.as_(team.finance)
    assert client.post(f"/api/decisions/{decision}/confirm", headers=csrf).status_code == 403
    client, csrf = team.as_(team.president)
    assert (
        client.post(f"/api/decisions/{decision}/confirm", headers=csrf).json()["effective"] is True
    )
    assert _status(team, movement) == "cancelled"
    again = client.post(f"/api/decisions/{decision}/confirm", headers=csrf)
    assert again.status_code == 409


def test_rules_and_visibility(team: Team, app_engine: Engine) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    movement = str(_propose(team, _subscription(associate)).json()["id"])
    not_suspended = _decide(
        team, team.president, capital_movement_id=movement, capital_outcome="lift"
    )
    assert not_suspended.status_code == 409 and _code(not_suspended) == "movement_not_suspended"
    assert _decide(team, team.founder).status_code == 403  # un fondateur n'inscrit pas
    assert _code(_decide(team, team.president, decided_on="2099-01-01")) == "decision_in_future"
    assert _decide(team, team.president, capital_outcome="lift").status_code == 422
    assert team.as_(team.founder)[0].get("/api/decisions").status_code == 200
    assert team.as_(team.employee)[0].get("/api/decisions").status_code == 403


def test_recording_requires_recent_authentication(team: Team) -> None:
    team.as_(team.president)
    team.clock.advance(minutes=6)
    refused = _decide(team, team.president)
    assert refused.status_code == 403 and _code(refused) == "reauthentication_required"


def test_decisions_are_append_only(app_engine: Engine, migrated_db: None) -> None:
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.decisions SET title = 'x'",
            "DELETE FROM jini.decision_confirmations",
        ):
            with pytest.raises(DBAPIError, match="permission"):
                c.execute(text(statement))
            c.rollback()
