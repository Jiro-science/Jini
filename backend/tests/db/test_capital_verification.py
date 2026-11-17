"""Vérification des lignes et signalements sur le capital (#86, SPEC §4.4, §5.2, §5.6, D20, D39)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from jini.capital.service import make_effective, objection_period, unverified_owner_emails

from .capital_support import Team, _act, _code, _propose, _register, _subscription, _view


@pytest.fixture
def effective_line(team: Team, app_engine: Engine, migrator_engine: Engine, settings: Any) -> str:
    """Souscription effective de l'associé extérieur, qui a une adresse."""
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "SELECT id, 'Ali', 'Associé', 'associe@example.org' FROM jini.users "
                "WHERE idp_subject = :s"
            ),
            {"s": team.associate},
        )
    shareholder = _register(team, app_engine, team.associate, "external_shareholder")
    movement = _propose(team, _subscription(shareholder)).json()["id"]
    _act(team, team.president, movement, "validate")
    period = objection_period(settings.capital_objection_days)
    make_effective(app_engine, team.clock.now + period, period)
    return str(movement)


def _post(team: Team, sub: str, path: str, body: Any = None) -> Any:
    client, csrf = team.as_(sub)
    return client.post(path, json=body, headers=csrf)


def test_owner_verifies_own_effective_line_once(
    team: Team, effective_line: str, app_engine: Engine
) -> None:
    assert (
        _post(team, team.founder, f"/api/capital/movements/{effective_line}/verify").status_code
        == 404
    )
    with Session(app_engine) as db:
        assert unverified_owner_emails(db) == ["associe@example.org"]
    done = _post(team, team.associate, f"/api/capital/movements/{effective_line}/verify")
    assert done.status_code == 200
    again = _post(team, team.associate, f"/api/capital/movements/{effective_line}/verify")
    assert again.status_code == 409 and _code(again) == "line_already_verified"
    [movement] = _view(team, team.associate).json()["movements"]
    assert movement["mine"] is True and movement["verified_by_me"] is True
    with Session(app_engine) as db:
        assert unverified_owner_emails(db) == []


def test_a_proposed_line_cannot_be_verified(team: Team, app_engine: Engine) -> None:
    shareholder = _register(team, app_engine, team.founder, "founder")
    movement = _propose(team, _subscription(shareholder)).json()["id"]
    refused = _post(team, team.founder, f"/api/capital/movements/{movement}/verify")
    assert refused.status_code == 409 and _code(refused) == "line_not_effective"


def test_report_is_handled_by_an_unconcerned_founder(
    team: Team, effective_line: str, application: Any, app_engine: Engine
) -> None:
    from jini.mail import MemorySender

    application.state.mail_sender = MemorySender(application.state.settings)
    url = f"/api/capital/movements/{effective_line}/reports"
    assert _post(team, team.associate, url, {"kind": "dispute", "reason": "x"}).status_code == 422
    assert (
        _post(team, team.employee, url, {"kind": "dispute", "reason": "Mauvais prix"}).status_code
        == 403
    )
    opened = _post(
        team, team.associate, url, {"kind": "dispute", "reason": "Le prix unitaire est faux"}
    )
    assert opened.status_code == 201
    report = opened.json()
    assert report["status"] == "open" and report["to_decision_register"] is False
    assert _view(team, team.associate).json()["movements"][0]["contested"] is True

    # Seul le fondateur désigné traite ; clore exige un motif. La rotation peut désigner un autre
    # fondateur présent dans la base de test : on agit au nom de celui qu'elle a choisi.
    with app_engine.connect() as c:
        handler = c.execute(
            text(
                "SELECT u.idp_subject FROM jini.reports r JOIN jini.users u ON u.id = r.handler_id "
                "WHERE r.id = :r"
            ),
            {"r": report["id"]},
        ).scalar_one()
    base = f"/api/capital/reports/{report['id']}"
    assert (
        _post(team, team.associate, f"{base}/status", {"status": "under_review"}).status_code == 403
    )
    assert _post(team, handler, f"{base}/status", {"status": "resolved"}).status_code == 422
    assert (
        _post(team, handler, f"{base}/status", {"status": "under_review"}).json()["status"]
        == "under_review"
    )
    _post(team, team.associate, f"{base}/messages", {"body": "Voici le bon prix"})
    closed = _post(
        team,
        team.founder,
        f"{base}/status",
        {"status": "resolved", "reason": "Correction proposée"},
    )
    assert closed.json()["status"] == "resolved" and len(closed.json()["messages"]) == 1
    assert _view(team, team.associate).json()["movements"][0]["contested"] is False


def test_reports_are_visible_to_author_handler_and_founders_only(
    team: Team, effective_line: str, create_user: Any, assign: Any
) -> None:
    from jini.identity.roles import Capacity

    _post(
        team,
        team.associate,
        f"/api/capital/movements/{effective_line}/reports",
        {"kind": "error", "reason": "Date erronée"},
    )
    assert len(team.as_(team.associate)[0].get("/api/capital/reports").json()["reports"]) == 1
    assert len(team.as_(team.founder)[0].get("/api/capital/reports").json()["reports"]) == 1
    # Le Président (non fondateur) ne voit pas un signalement qui ne le concerne pas.
    assert team.as_(team.president)[0].get("/api/capital/reports").json()["reports"] == []
    outsider = create_user()
    assign(outsider, capacity=Capacity.EXTERNAL_SHAREHOLDER)
    assert (
        team.as_(outsider)[0].get("/api/capital/reports").status_code == 403
    )  # RG-02 : aucune action


def test_no_unconcerned_founder_goes_to_the_decision_register(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    """Le seul fondateur est partie : personne pour traiter (§5.6)."""
    shareholder = _register(team, app_engine, team.founder, "founder")
    movement = _propose(team, _subscription(shareholder)).json()["id"]
    _act(team, team.president, movement, "validate")
    period = objection_period(settings.capital_objection_days)
    make_effective(app_engine, team.clock.now + period, period)
    opened = _post(
        team,
        team.founder,
        f"/api/capital/movements/{movement}/reports",
        {"kind": "omission", "reason": "Un apport manque"},
    )
    assert opened.status_code == 201 and opened.json()["to_decision_register"] is True


def test_reminders_only_on_mondays(app_engine: Engine, migrated_db: None, settings: Any) -> None:
    from jini.capital.service import remind_unverified
    from jini.mail import MemorySender

    sender = MemorySender(settings)
    assert (
        remind_unverified(app_engine, sender, datetime(2026, 11, 17, 7, tzinfo=UTC)) == 0
    )  # mardi
    assert sender.sent == []
