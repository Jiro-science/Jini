"""Durées de session et identité confirmée (ADR-0062) : plus courtes pour un rôle sensible, relues à
chaque demande, et annoncées à l'interface sans prolonger la session."""

from datetime import datetime
from typing import Any

import pytest
from sqlalchemy import Engine

from jini.identity.roles import Capacity, Function

from .capital_support import Team

PASSIVE = {"X-Jini-Passive": "1"}


def _closes(team: Team, sub: str) -> float:
    """Minutes avant la fermeture annoncée, demandées sans donner signe de vie."""
    body = team.as_(sub)[0].get("/api/auth/session", headers=PASSIVE).json()
    return (datetime.fromisoformat(body["closes_at"]) - team.clock.now).total_seconds() / 60


@pytest.mark.parametrize(
    ("role", "minutes"),
    [
        ({"function": Function.PRESIDENT}, 120),
        ({"function": Function.FINANCE}, 120),
        ({"function": Function.TECH_ADMIN}, 120),
        ({"capacity": Capacity.FOUNDER}, 120),
        ({"function": Function.EMPLOYEE}, 480),
        ({"function": Function.HR}, 480),
        ({"capacity": Capacity.EXTERNAL_SHAREHOLDER}, 480),
    ],
)
def test_inactivity_depends_on_the_role(
    team: Team, create_user: Any, assign: Any, role: dict[str, Any], minutes: int
) -> None:
    sub = create_user()
    assign(sub, **role)
    client, _ = team.as_(sub)
    assert _closes(team, sub) == minutes
    team.clock.advance(minutes=minutes)
    assert client.get("/api/auth/session", headers=PASSIVE).status_code == 200
    team.clock.advance(minutes=1)
    assert client.get("/api/auth/session").status_code == 401


def test_a_sensitive_role_received_meanwhile_shortens_the_session(
    team: Team, create_user: Any, assign: Any
) -> None:
    sub = create_user()
    assign(sub, function=Function.EMPLOYEE)
    client, _ = team.as_(sub)
    team.clock.advance(minutes=130)
    assert client.get("/api/auth/session", headers=PASSIVE).status_code == 200
    assign(sub, function=Function.FINANCE)
    assert client.get("/api/auth/session", headers=PASSIVE).status_code == 401


def test_the_announced_end_follows_activity_and_never_exceeds_twelve_hours(team: Team) -> None:
    client, _ = team.as_(team.president)
    team.clock.advance(minutes=118)
    # Regarder l'heure de fin ne la repousse pas ; le geste de la personne, si.
    assert _closes(team, team.president) == _closes(team, team.president) == 2
    assert client.get("/api/auth/session").status_code == 200
    assert _closes(team, team.president) == 120
    for _ in range(5):
        team.clock.advance(minutes=110)
        assert client.get("/api/auth/session").status_code == 200
    # 118 + 550 minutes depuis la connexion : il en reste 52 sur douze heures.
    assert _closes(team, team.president) == 52


def test_identity_stays_confirmed_fifteen_minutes(team: Team, app_engine: Engine) -> None:
    client, csrf = team.as_(team.president)
    decision = {
        "type": "other",
        "title": "Essai",
        "decided_on": team.clock.now.date().isoformat(),
        "description": "Essai de durée",
    }
    team.clock.advance(minutes=14)
    accepted = client.post("/api/decisions", json=decision, headers=csrf)
    assert accepted.status_code != 403, accepted.text
    team.clock.advance(minutes=2)
    refused = client.post("/api/decisions", json=decision, headers=csrf)
    assert refused.json()["detail"]["code"] == "reauthentication_required"
