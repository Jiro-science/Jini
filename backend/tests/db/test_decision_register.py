"""Registre des décisions complet (#17, §6.G) : forme, motifs, participants, liens vers un
objectif ; liens et participants inconnus refusés ; ajout seul. Noms inventés."""

import uuid

from sqlalchemy import Engine, text

from .capital_support import Team, _code
from .test_lot_cloture_pouvoirs import _decision, _get, _post


def test_a_decision_records_its_form_grounds_participants_and_links(
    team: Team, app_engine: Engine
) -> None:
    objective = _post(
        team,
        team.president,
        "/api/objectives",
        {
            "title": "Ouvrir Port-Gentil",
            "rationale": "Deuxième ville du pays",
            "priority": "high",
            "items": [],
        },
    )
    assert objective.status_code == 201, objective.text
    founder = team.user_id(app_engine, team.founder)
    extra = {
        "form": "assembly",
        "grounds": "Développement régional voté à l'unanimité",
        "participants": [{"user_id": founder}, {"name": "Maître Fictif (invité)"}],
        "links": [{"target_type": "objective", "target_id": objective.json()["id"]}],
    }
    recorded = _decision(team, team.president, **extra)
    assert recorded.status_code == 201, recorded.text
    body = recorded.json()
    assert body["form"] == "assembly" and body["grounds"].startswith("Développement")
    assert "Maître Fictif (invité)" in body["participants"] and len(body["participants"]) == 2
    assert body["links"] == [
        {
            "target_type": "objective",
            "target_id": objective.json()["id"],
            "label": "Ouvrir Port-Gentil",
        }
    ]
    listed = _get(team, team.founder, "/api/decisions").json()["decisions"]
    assert any(d["id"] == body["id"] and d["links"] for d in listed)


def test_unknown_links_and_participants_are_refused(team: Team) -> None:
    ghost = {"target_type": "asset", "target_id": str(uuid.uuid4())}
    assert _code(_decision(team, team.president, links=[ghost])) == "link_not_found"
    both = {"user_id": str(uuid.uuid4()), "name": "Deux fois"}
    assert _code(_decision(team, team.president, participants=[both])) == "participant_invalid"
    assert _decision(team, team.president, form="vote_secret").status_code == 422


def test_the_register_is_append_only(team: Team, app_engine: Engine) -> None:
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.decision_participants SET name = 'x'",
            "DELETE FROM jini.decision_links",
        ):
            try:
                c.execute(text(statement))
            except Exception as error:
                assert "permission denied" in str(error)
                c.rollback()
            else:
                raise AssertionError(statement)
