"""Audit du 22/12/2026, E4 (porteur : « seulement prévenir ») : une décision par laquelle
l'auteur se nomme lui-même, ou qui change un rôle sensible, prend effet comme avant, mais tous
les fondateurs reçoivent un mail sans nom. Noms inventés."""

from datetime import date
from typing import Any

from sqlalchemy import Engine, text

from jini.identity.roles import Function
from jini.mail import MemorySender, NotificationTitle

from .capital_support import Team

TODAY = date(2026, 1, 15)


def _profile(engine: Engine, team: Team, sub: str, given: str) -> None:
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "VALUES (:u, :g, 'Fictif', :e)"
            ),
            {"u": team.user_id(engine, sub), "g": given, "e": f"{given.lower()}@example.test"},
        )


def _decision(team: Team, sub: str, appointments: list[dict[str, Any]]) -> Any:
    client, csrf = team.as_(sub)
    body = {
        "decided_on": TODAY.isoformat(),
        "title": "Assemblée",
        "summary": "Nomination",
        "appointments": appointments,
    }
    return client.post("/api/decisions", json=body, headers=csrf)


def test_founders_are_told_when_the_president_appoints_himself(
    team: Team, application: Any, migrator_engine: Engine, create_user: Any, assign: Any
) -> None:
    sender = MemorySender(application.state.settings)
    application.state.mail_sender = sender
    _profile(migrator_engine, team, team.founder, "Fonda")
    _profile(migrator_engine, team, team.president, "Pres")
    president = team.user_id(migrator_engine, team.president)
    alert = NotificationTitle.DECISION_SENSITIVE.value

    # Le Président se donne la fonction finance : effet immédiat, fondateurs prévenus.
    itself = {"kind": "appoint", "person_id": president, "function": "finance"}
    recorded = _decision(team, team.president, [itself])
    assert recorded.status_code == 201, recorded.text
    assert recorded.json()["effective"] is True
    alerts = [m for m in sender.sent if alert in m.text]
    assert [m.recipients for m in alerts] == [("fonda@example.test",)]
    assert "Pres" not in alerts[0].text

    # Nommer un employé directeur général : pas un rôle sensible, pas d'alerte.
    sender.sent.clear()
    newcomer = create_user()
    assign(newcomer, function=Function.EMPLOYEE)
    plain = {
        "kind": "appoint",
        "person_id": team.user_id(migrator_engine, newcomer),
        "function": "general_manager",
    }
    second = _decision(team, team.president, [plain])
    assert second.status_code == 201, second.text
    assert not [m for m in sender.sent if alert in m.text]
