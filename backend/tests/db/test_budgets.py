"""Budgets mensuels par pôle (SPEC §6.C) : saisie, périmètre, réel des dépenses approuvées,
alertes à 80 % puis au dépassement, ajout seul."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.budgets.service import alert_budgets
from jini.dates import local_day
from jini.mail import MemorySender

from .test_expenses import Office, office  # noqa: F401 (décor partagé)


def _set(office: Office, sub: str, amount: str, department: str | None = None) -> Any:  # noqa: F811
    client, csrf = office.team.as_(sub)
    month = local_day(office.team.clock.now).replace(day=1).isoformat()
    body = {
        "department_id": department or office.ops,
        "month": month,
        "amount_xaf": amount,
        "rationale": "Budget du mois",
    }
    return client.post("/api/budgets", json=body, headers=csrf)


def _view(office: Office, sub: str) -> Any:  # noqa: F811
    client, _ = office.team.as_(sub)
    return client.get("/api/budgets")


def _line(office: Office, sub: str, name: str = "Ops") -> dict[str, Any]:  # noqa: F811
    return next(line for line in _view(office, sub).json()["lines"] if line["department"] == name)


def test_budgets_need_a_session(client: TestClient) -> None:
    assert client.get("/api/budgets").status_code == 401
    assert client.get("/api/budgets/history").status_code == 401


def test_finance_sets_budgets_and_heads_see_theirs(office: Office) -> None:  # noqa: F811
    team = office.team
    assert _set(office, team.employee, "100000").status_code == 403
    assert _set(office, office.head, "100000").status_code == 403
    assert _set(office, team.finance, "100000").status_code == 201
    # Un nouveau budget remplace le précédent, sans l'effacer.
    assert _set(office, team.president, "200000").status_code == 201
    assert _line(office, team.finance)["budget_xaf"] == "200000"
    # Le responsable voit son pôle seulement ; l'employé n'a pas accès ; le fondateur voit tout.
    assert [line["department"] for line in _view(office, office.head).json()["lines"]] == ["Ops"]
    assert _view(office, team.employee).status_code == 403
    assert {"Ops", "Tech"} <= {
        line["department"] for line in _view(office, team.founder).json()["lines"]
    }
    assert _view(office, team.associate).status_code == 403


def test_spending_counts_approved_expenses_and_alerts_once(
    office: Office,  # noqa: F811
    app_engine: Engine,
    settings: Any,
    migrator_engine: Engine,
) -> None:
    team = office.team
    spent_on = local_day(team.clock.now).isoformat()
    _set(office, team.finance, "100000")
    pending = office.submit(team.employee, amount="90000", spent_on=spent_on).json()["id"]
    assert _line(office, team.finance)["spent_xaf"] == "0"  # pas encore approuvée
    office.act(office.head, pending, "approve")
    line = _line(office, team.finance)
    assert line["spent_xaf"] == "90000" and line["level"] == "warning"
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "SELECT id, 'Fia', 'Finance', 'finance@example.org' FROM jini.users "
                "WHERE idp_subject = :s ON CONFLICT (user_id) DO UPDATE SET email = EXCLUDED.email"
            ),
            {"s": team.finance},
        )
    sender = MemorySender(settings)
    assert alert_budgets(app_engine, sender, team.clock.now, settings) == 1
    assert alert_budgets(app_engine, sender, team.clock.now, settings) == 0  # une fois par niveau
    more = office.submit(team.employee, amount="20000", spent_on=spent_on).json()["id"]
    office.act(office.head, more, "approve")
    # Au-delà du budget, le Président valide aussi (RG-61).
    assert _line(office, team.finance)["level"] == "warning"
    office.act(team.president, more, "approve")
    assert _line(office, team.finance)["level"] == "over"
    assert alert_budgets(app_engine, sender, team.clock.now, settings) == 1
    assert all("90" not in m.text for m in sender.sent)  # aucun montant dans le mail


def test_budgets_are_append_only(office: Office, app_engine: Engine) -> None:  # noqa: F811
    _set(office, office.team.finance, "100000")
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.department_budgets SET amount_xaf = 1",
            "DELETE FROM jini.department_budgets",
        ):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(statement))
            c.rollback()


def test_days_and_history_stay_in_the_scope_of_the_reader(office: Office) -> None:  # noqa: F811
    team = office.team
    today = local_day(team.clock.now)
    _set(office, team.finance, "100000")
    _set(office, team.finance, "50000", office.tech)
    for amount in ("30000", "20000"):
        expense = office.submit(team.employee, amount=amount, spent_on=today.isoformat())
        office.act(office.head, expense.json()["id"], "approve")
    office.submit(team.employee, amount="7000", spent_on=today.isoformat())  # pas approuvée
    line = _line(office, team.finance)
    assert line["days"] == [{"day": today.isoformat(), "amount_xaf": "50000"}]
    assert line["spent_xaf"] == "50000"

    def past(sub: str) -> Any:
        client, _ = team.as_(sub)
        return client.get("/api/budgets/history")

    month = today.replace(day=1).isoformat()
    ops = [p for p in past(team.finance).json()["lines"] if p["department_id"] == office.ops]
    # Du premier budget saisi au mois en cours.
    assert [(p["month"], p["budget_xaf"], p["spent_xaf"]) for p in ops][-1] == (
        month,
        "100000",
        "50000",
    )
    # Un responsable ne voit que son pôle ; un employé et un associé, rien.
    assert {p["department_id"] for p in past(office.head).json()["lines"]} == {office.ops}
    assert {office.ops, office.tech} <= {
        p["department_id"] for p in past(team.founder).json()["lines"]
    }
    for outsider in (team.employee, team.associate):
        assert past(outsider).status_code == 403
