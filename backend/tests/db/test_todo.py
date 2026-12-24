"""« À faire pour moi » (#22) : tâches calculées depuis les circuits, ses propres tâches seulement,
et notifications par mail sans donnée."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.capital.service import make_effective, objection_period
from jini.mail import MemorySender

from .capital_support import Team, _act, _propose, _register, _subscription
from .login_support import _sign_in


def _kinds(team: Team, sub: str) -> list[str]:
    client, _ = team.as_(sub)
    return sorted(t["kind"] for t in client.get("/api/todo").json()["tasks"])


def test_todo_requires_a_session(client: TestClient) -> None:
    assert client.get("/api/todo").status_code == 401


def test_tasks_follow_the_capital_circuit(
    team: Team, app_engine: Engine, migrator_engine: Engine, application: Any, settings: Any
) -> None:
    sender = MemorySender(settings)
    application.state.mail_sender = sender
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "SELECT id, 'Pia', 'Présidente', 'presidente@example.org' FROM jini.users "
                "WHERE idp_subject = :s"
            ),
            {"s": team.president},
        )
    try:
        associate = _register(team, app_engine, team.associate, "external_shareholder")
        movement = _propose(team, _subscription(associate)).json()["id"]
        # Le Président est prévenu par un mail sans donnée, et voit la tâche.
        assert [m.recipients for m in sender.sent] == [("presidente@example.org",)]
        assert "XAF" not in sender.sent[0].text and associate not in sender.sent[0].text
        assert _kinds(team, team.president) == ["capital_validate"]
        assert _kinds(team, team.finance) == []  # auteur : rien à valider
        assert _kinds(team, team.employee) == []

        _act(team, team.president, movement, "validate")
        client, _ = team.as_(team.founder)
        [task] = client.get("/api/todo").json()["tasks"]
        assert task["kind"] == "capital_oppose_possible" and task["due_at"] is not None
        assert _kinds(team, team.president) == []

        period = objection_period(settings.capital_objection_days)
        make_effective(app_engine, team.clock.now + period.initial, period)
        client, _ = team.as_(team.associate)
        body = client.get("/api/todo").json()
        # Sa ligne à vérifier, et ce qu'il lui reste à libérer (échéance de la souscription).
        assert [t["kind"] for t in body["tasks"]] == ["capital_verify", "capital_payment"]
        assert body["tasks"][1]["due_at"].startswith("2027-03-31")
        assert body["dashboard"] == {"my_shares": 100, "total_shares": 100}
        # Un employé ne voit rien du capital, pas même son total (SPEC §3.2).
        client, _ = team.as_(team.employee)
        assert client.get("/api/todo").json()["dashboard"] == {"my_shares": 0, "total_shares": 0}
        assert _kinds(team, team.founder) == []  # délai écoulé : plus d'opposition possible
    finally:
        with migrator_engine.begin() as c:
            c.execute(
                text("DELETE FROM jini.person_profiles WHERE email = 'presidente@example.org'")
            )


def test_without_a_passkey_a_sensitive_role_sees_only_personal_tasks(
    team: Team, app_engine: Engine, client: TestClient
) -> None:
    """Red team M1 : le Président connecté sans passkey (mot de passe et TOTP) ne voit pas, sur
    son tableau de bord, le mouvement de capital qui attend sa validation (D25)."""
    holder = _register(team, app_engine, team.associate, "external_shareholder")
    assert _propose(team, _subscription(holder)).status_code == 201
    assert "capital_validate" in _kinds(team, team.president)

    _sign_in(client, team.idp, team.president, claims={"amr": ["pwd", "otp", "mfa"]})
    tasks = client.get("/api/todo").json()["tasks"]
    assert tasks == [], tasks
