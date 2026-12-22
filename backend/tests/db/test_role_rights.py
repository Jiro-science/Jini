"""Droits des rôles par décision (porteur, 18/11/2026) : la finance inscrit, le Président ne
confirme pas seul, un fondateur confirme ; alors seulement le rôle reçoit le droit. Noms
inventés."""

from typing import Any

from sqlalchemy import Engine, text

from jini.identity.roles import Function

from .capital_support import Team, _code
from .test_lot_cloture_pouvoirs import _decision, _permissions, _post


def _granted(app_engine: Engine) -> int:
    with app_engine.connect() as c:
        return int(
            c.execute(
                text("SELECT count(*) FROM jini.audit_events WHERE action = 'role.right_granted'")
            ).scalar_one()
        )


def test_a_role_receives_a_right_only_after_a_founder_confirms(
    team: Team, app_engine: Engine, create_user: Any, assign: Any
) -> None:
    manager = create_user()
    assign(manager, function=Function.GENERAL_MANAGER)
    assert "capital.read" not in _permissions(team, manager)
    grant = {"role": "general_manager", "permission": "capital.read", "granted": True}
    before = _granted(app_engine)
    recorded = _decision(team, team.finance, rights=[grant])
    assert recorded.status_code == 201, recorded.text
    assert recorded.json()["effective"] is False
    assert recorded.json()["rights"] == [grant]
    decision = recorded.json()["id"]
    # Jamais par le Président seul : il ne confirme pas un changement de droits.
    assert _post(team, team.president, f"/api/decisions/{decision}/confirm").status_code == 403
    assert "capital.read" not in _permissions(team, manager)
    confirmed = _post(team, team.founder, f"/api/decisions/{decision}/confirm")
    assert confirmed.status_code == 200 and confirmed.json()["effective"] is True
    team.clock.advance(seconds=1)
    assert "capital.read" in _permissions(team, manager)
    # Le journal d'audit n'est jamais vidé (ajout seul) : on compte ce que la décision ajoute.
    assert _granted(app_engine) == before + 1


def test_guardrails_are_never_settable(team: Team) -> None:
    for right in (
        {"role": "tech_admin", "permission": "capital.read", "granted": True},
        {"role": "president", "permission": "decisions.record", "granted": False},
        {"role": "employee", "permission": "vault.use", "granted": False},
    ):
        refused = _decision(team, team.finance, rights=[right])
        assert _code(refused) == "decision_rights_invalid", right
    # Un employé n'inscrit rien.
    right = {"role": "general_manager", "permission": "capital.read", "granted": True}
    assert _decision(team, team.employee, rights=[right]).status_code == 403


def test_rights_changes_are_append_only(team: Team, app_engine: Engine) -> None:
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.role_right_changes SET granted = true",
            "DELETE FROM jini.decision_role_rights",
        ):
            try:
                c.execute(text(statement))
            except Exception as error:
                assert "permission denied" in str(error)
                c.rollback()
            else:
                raise AssertionError(statement)


def test_a_founder_cannot_slip_an_appointment_into_a_rights_change(
    team: Team, app_engine: Engine
) -> None:
    """Red team H1 : un fondateur inscrit les droits des rôles, mais une nomination à la finance
    glissée dans la même décision est refusée ; elle passe par le Président ou la finance."""
    employee = team.user_id(app_engine, team.employee)
    grant = {"role": "employee", "permission": "expenses.validate", "granted": True}
    appointment = {"kind": "appoint", "person_id": employee, "function": "finance"}
    smuggled = _decision(team, team.founder, rights=[grant], appointments=[appointment])
    assert smuggled.status_code == 403, smuggled.text
    assert _code(smuggled) == "decision_record_refused"
    assert _decision(team, team.founder, rights=[grant]).status_code == 201
