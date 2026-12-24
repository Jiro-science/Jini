"""Registre des décisions minimal (#17, ADR-0017) et son effet sur le capital (§5.2)."""

import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import DBAPIError

from jini.capital.service import make_effective, objection_period
from jini.mail import MemorySender, NotificationTitle

from .capital_support import Team, _act, _code, _propose, _register, _subscription, _view, together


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
    period = objection_period(settings.capital_objection_days)
    # Levée après la fin du délai initial : un nouveau délai s'ouvre, une opposition reste possible.
    team.clock.now += period.initial + timedelta(days=1)
    team.clients.clear()  # une semaine plus tard, les sessions sont fermées
    lifted = _decide(team, team.president, capital_movement_id=movement, capital_outcome="lift")
    assert lifted.status_code == 201 and lifted.json()["effective"] is True
    assert _status(team, movement) == "validated"
    make_effective(app_engine, team.clock.now, period)
    assert _status(team, movement) == "validated"
    client, _ = team.as_(team.founder)
    [task] = [
        t for t in client.get("/api/todo").json()["tasks"] if t["kind"] == "capital_oppose_possible"
    ]
    assert datetime.fromisoformat(task["due_at"]) == team.clock.now + period.after_lift
    assert _act(team, team.founder, movement, "oppose", "").status_code == 422  # motif obligatoire
    again = _act(team, team.founder, movement, "oppose", "Toujours contestable")
    assert again.json()["status"] == "suspended"
    team.clock.advance(minutes=1)
    assert (
        _decide(
            team, team.president, capital_movement_id=movement, capital_outcome="lift"
        ).status_code
        == 201
    )
    make_effective(app_engine, team.clock.now + period.after_lift, period)
    assert _status(team, movement) == "effective"


def test_founders_are_told_when_a_new_period_opens(
    team: Team, app_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[tuple[set[uuid.UUID], NotificationTitle]] = []

    def notify(_db: Any, _sender: Any, users: Any, title: NotificationTitle, **_: Any) -> int:
        told.append((set(users), title))
        return 0

    monkeypatch.setattr("jini.decisions.routes.notify", notify)
    movement = _suspended(team, app_engine)
    # Inscrite par la finance : rien ne s'ouvre avant la confirmation du Président.
    recorded = _decide(team, team.finance, capital_movement_id=movement, capital_outcome="lift")
    assert NotificationTitle.CAPITAL_OBJECTION_OPEN not in [title for _, title in told]
    client, csrf = team.as_(team.president)
    path = f"/api/decisions/{recorded.json()['id']}/confirm"
    assert client.post(path, headers=csrf).json()["effective"] is True
    users, title = told[-1]
    assert title is NotificationTitle.CAPITAL_OBJECTION_OPEN
    assert team.user_id(app_engine, team.founder) in {str(u) for u in users}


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
    # Quatre confirmations au même instant : une seule passe, sans erreur interne.
    sent = together(lambda: client.post(f"/api/decisions/{decision}/confirm", headers=csrf))
    assert sorted(r.status_code for r in sent) == [200, 409, 409, 409]
    assert next(r for r in sent if r.status_code == 200).json()["effective"] is True
    assert _status(team, movement) == "cancelled"
    again = client.post(f"/api/decisions/{decision}/confirm", headers=csrf)
    assert again.status_code == 409


def test_founders_are_told_when_the_period_after_a_lift_changes(
    team: Team, app_engine: Engine, migrator_engine: Engine, application: Any
) -> None:
    sender = application.state.mail_sender = MemorySender(application.state.settings)
    with migrator_engine.begin() as c:
        for sub, email in (
            (team.founder, "fondateur@example.org"),
            (team.finance, "finance@example.org"),
        ):
            c.execute(
                text(
                    "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                    "SELECT id, 'Eli', 'Fictif', :m FROM jini.users WHERE idp_subject = :s "
                    "ON CONFLICT (user_id) DO UPDATE SET email = :m"
                ),
                {"m": email, "s": sub},
            )
    client, csrf = team.as_(team.president)
    change = {"key": "capital_lift_objection_days", "rationale": "Équipe en voyage"}
    # Jamais moins d'un jour, même par un détour : le Président lève aussi les oppositions.
    for value in ("0", "-1", "00", "0,5", ""):
        refused = client.post("/api/settings", json={**change, "value": value}, headers=csrf)
        assert refused.status_code == 422, value
    assert sender.sent == []
    for value in ("1", "4"):
        sender.sent.clear()
        changed = client.post("/api/settings", json={**change, "value": value}, headers=csrf)
        assert changed.status_code == 200, changed.text
        [mail] = sender.sent
        assert mail.recipients == ("fondateur@example.org",)
        assert NotificationTitle.LIFT_OBJECTION_CHANGED.value in mail.text
        # Le pourquoi se lit dans Jini, jamais dans le mail (ADR-0008).
        assert "/reglages" in mail.text and "voyage" not in mail.text
    history = team.as_(team.founder)[0].get("/api/settings").json()["history"]
    assert history[0]["rationale"] == "Équipe en voyage"
    # Un autre réglage ne prévient personne.
    sender.sent.clear()
    other = {"key": "commitment_lead_days", "value": "20", "rationale": "Plus tôt"}
    assert client.post("/api/settings", json=other, headers=csrf).status_code == 200
    assert sender.sent == []


def test_the_president_sets_the_period_after_a_lift(team: Team, app_engine: Engine) -> None:
    client, csrf = team.as_(team.president)
    path = "/api/settings"
    change = {"key": "capital_lift_objection_days", "value": "5", "rationale": "Équipe en voyage"}
    assert client.post(path, json={**change, "value": "0"}, headers=csrf).status_code == 422
    assert client.post(path, json=change, headers=csrf).status_code == 200
    movement = _suspended(team, app_engine)
    team.clock.now += timedelta(days=10)
    team.clients.clear()
    _decide(team, team.president, capital_movement_id=movement, capital_outcome="lift")
    [seen] = [m for m in _view(team, team.founder).json()["movements"] if m["id"] == movement]
    assert datetime.fromisoformat(seen["objection_until"]) == team.clock.now + timedelta(days=5)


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
    team.clock.advance(minutes=16)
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


def test_the_list_does_not_query_once_per_decision(team: Team) -> None:
    """Trouvé sur la démo (24/12/2026) : une quinzaine de requêtes par décision."""
    client, _ = team.as_(team.president)
    queries: list[str] = []

    def count(_connection: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        queries.append(statement)

    def cost() -> int:
        queries.clear()
        assert client.get("/api/decisions").status_code == 200
        return len(queries)

    _decide(team, team.president)
    event.listen(Engine, "before_cursor_execute", count)
    try:
        few = cost()
        for _ in range(5):
            _decide(team, team.president)
        assert cost() == few
    finally:
        event.remove(Engine, "before_cursor_execute", count)
