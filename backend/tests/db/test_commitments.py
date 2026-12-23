"""Engagements récurrents (SPEC §6.D) : gestion, périmètre, génération des dépenses (circuit
5.3), montants datés (RG-15), statut, « Toujours utile ? », ajout seul. Noms inventés."""

from datetime import date, timedelta
from typing import Any, get_args

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.commitments.models import KINDS
from jini.commitments.routes import Kind
from jini.commitments.service import ask_still_useful, generate_expenses
from jini.dates import local_day
from jini.identity.roles import Function
from jini.mail import MemorySender

from .capital_support import _code
from .test_expenses import Office, office  # noqa: F401 (décor partagé)


def _body(office: Office, engine: Engine, **extra: Any) -> dict[str, Any]:  # noqa: F811
    team = office.team
    first = local_day(team.clock.now) + timedelta(days=5)
    return {
        "name": "Loyer du bureau",
        "kind": "rent",
        "referent_id": team.user_id(engine, team.employee),
        "department_id": office.ops,
        "category_id": office.category,
        "rationale": "Bureau de l'équipe opérations",
        "periodicity": "monthly",
        "first_due_on": first.isoformat(),
        "amount": "300000",
        **extra,
    }


def _post(office: Office, sub: str, path: str, body: Any) -> Any:  # noqa: F811
    client, csrf = office.team.as_(sub)
    return client.post(path, json=body, headers=csrf)


def _list(office: Office, sub: str) -> Any:  # noqa: F811
    client, _ = office.team.as_(sub)
    return client.get("/api/commitments")


def test_kinds_match_the_database() -> None:
    assert set(get_args(Kind)) == set(KINDS)


def test_commitments_need_a_session(client: TestClient) -> None:
    assert client.get("/api/commitments").status_code == 401
    assert client.post("/api/commitments", json={}).status_code in (401, 403)


def test_finance_manages_and_each_sees_its_scope(
    office: Office,  # noqa: F811
    app_engine: Engine,
) -> None:
    team = office.team
    body = _body(office, app_engine)
    assert _post(office, team.employee, "/api/commitments", body).status_code == 403
    assert _post(office, office.head, "/api/commitments", body).status_code == 403
    created = _post(office, team.finance, "/api/commitments", body)
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "active"
    assert created.json()["current_amount_xaf"] is None  # le montant vaut dès la 1re échéance
    assert created.json()["next_amount_xaf"] == "300000"  # mais il est déjà connu
    # Le référent voit le sien ; un autre employé rien ; fondateurs et Président tout.
    assert [c["mine"] for c in _list(office, team.employee).json()["commitments"]] == [True]
    assert _list(office, office.other).json()["commitments"] == []
    assert len(_list(office, team.founder).json()["commitments"]) == 1
    assert _list(office, team.founder).json()["can_manage"] is False
    assert _list(office, team.president).json()["can_manage"] is True
    assert _list(office, team.associate).status_code == 403


def test_expenses_are_generated_once_with_the_amount_in_force(
    office: Office,  # noqa: F811
    app_engine: Engine,
    settings: Any,
    migrator_engine: Engine,
) -> None:
    team = office.team
    commitment = _post(office, team.finance, "/api/commitments", _body(office, app_engine)).json()
    first = commitment["first_due_on"]
    # Nouveau montant après la 1re échéance, donc dès la 2e, quel que soit le jour (RG-15).
    after = (date.fromisoformat(first) + timedelta(days=1)).isoformat()
    raised = _post(
        office,
        team.finance,
        f"/api/commitments/{commitment['id']}/amounts",
        {"amount": "350000", "valid_from": after, "rationale": "Hausse du loyer"},
    )
    assert raised.status_code == 200, raised.text
    sender = MemorySender(settings)
    at = team.clock.now + timedelta(days=40)  # deux échéances dans les 15 jours suivants
    created = generate_expenses(app_engine, sender, at, lead_days=15, settings=settings)
    assert created == 2
    again = generate_expenses(app_engine, sender, at, lead_days=15, settings=settings)
    assert again == 0  # une seule dépense par échéance
    with migrator_engine.begin() as c:
        rows = c.execute(
            text(
                "SELECT e.amount_xaf, e.due_on, e.paid_by, "
                "e.author_id = (SELECT id FROM jini.users WHERE idp_subject = :s) "
                "FROM jini.expenses e JOIN jini.commitment_occurrences o ON o.expense_id = e.id "
                "ORDER BY e.due_on"
            ),
            {"s": team.employee},
        ).all()
    assert [int(r[0]) for r in rows] == [300000, 350000]
    assert all(r[2] == "company" and r[3] for r in rows)
    # La dépense suit le circuit 5.3 : le responsable du pôle doit la valider.
    client, _ = team.as_(office.head)
    tasks = [t["kind"] for t in client.get("/api/todo").json()["tasks"]]
    assert tasks.count("expense_validate") == 2


def test_a_corrected_amount_replaces_and_flags_the_expense(
    office: Office,  # noqa: F811
    app_engine: Engine,
    settings: Any,
    migrator_engine: Engine,
) -> None:
    team = office.team
    commitment = _post(office, team.finance, "/api/commitments", _body(office, app_engine)).json()
    path, first = f"/api/commitments/{commitment['id']}/amounts", commitment["first_due_on"]
    sender = MemorySender(settings)
    assert (
        generate_expenses(app_engine, sender, team.clock.now, lead_days=15, settings=settings) == 1
    )

    def flagged(sub: str) -> bool:
        client, _ = team.as_(sub)
        tasks = client.get("/api/todo").json()["tasks"]
        return "commitment_expense_outdated" in [t["kind"] for t in tasks]

    assert not flagged(team.finance)
    fix = {"amount": "350000", "valid_from": first, "rationale": "Erreur de saisie"}
    assert _post(office, team.employee, path, fix).status_code == 403
    assert _post(office, team.finance, path, {**fix, "rationale": " "}).status_code == 422
    # L'horloge du test est arrêtée : même au même instant, la dernière saisie gagne.
    corrected = _post(office, team.finance, path, fix).json()
    history = [(a["amount_xaf"], a["replaced"]) for a in corrected["amounts"]]
    assert history == [("300000", True), ("350000", False)]
    assert corrected["amounts"][0]["rationale"] == "Bureau de l'équipe opérations"
    assert corrected["outdated_expenses"] == [
        {
            "due_on": first,
            "amount_xaf": "300000",
            "expected_xaf": "350000",
            "paid": False,
            "correcting": False,
        }
    ]
    # La finance seule est avertie ; le référent ne voit pas ce signalement.
    assert flagged(team.finance)
    assert not flagged(team.employee) and not flagged(team.founder)
    for sub in (team.employee, team.founder):
        assert _list(office, sub).json()["commitments"][0]["outdated_expenses"] == []
    # La dépense, elle, n'a pas bougé.
    with migrator_engine.begin() as c:
        rows = c.execute(
            text(
                "SELECT e.id, e.amount_xaf FROM jini.expenses e "
                "JOIN jini.commitment_occurrences o ON o.expense_id = e.id"
            )
        ).all()
    assert [int(r[1]) for r in rows] == [300000]
    # Refusée par le circuit habituel : plus rien à signaler.
    refused = office.act(office.head, str(rows[0][0]), "reject", "Ancien montant")
    assert refused.status_code == 200, refused.text
    assert not flagged(team.finance)


def test_a_paid_expense_is_flagged_until_its_correction_is_approved(
    office: Office,  # noqa: F811
    app_engine: Engine,
    settings: Any,
    migrator_engine: Engine,
) -> None:
    team = office.team
    commitment = _post(office, team.finance, "/api/commitments", _body(office, app_engine)).json()
    generate_expenses(
        app_engine, MemorySender(settings), team.clock.now, lead_days=15, settings=settings
    )
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.expense_payments "
                "(expense_id, kind, paid_on, actor_id, occurred_at) "
                "SELECT o.expense_id, 'paid', CAST(:d AS date), "
                "(SELECT id FROM jini.users WHERE idp_subject = :s), :at "
                "FROM jini.commitment_occurrences o"
            ),
            {"d": local_day(team.clock.now), "s": team.finance, "at": team.clock.now},
        )
    fix = {
        "amount": "350000",
        "valid_from": commitment["first_due_on"],
        "rationale": "Erreur de saisie",
    }
    path = f"/api/commitments/{commitment['id']}/amounts"
    corrected = _post(office, team.finance, path, fix).json()
    assert [e["paid"] for e in corrected["outdated_expenses"]] == [True]

    def flagged() -> bool:
        client, _ = team.as_(team.finance)
        tasks = client.get("/api/todo").json()["tasks"]
        return "commitment_expense_outdated" in [t["kind"] for t in tasks]

    def outdated() -> list[Any]:
        listed = _list(office, team.finance).json()["commitments"][0]
        return [e["correcting"] for e in listed["outdated_expenses"]]

    assert flagged() and outdated() == [False]
    with migrator_engine.begin() as c:
        expense = c.execute(text("SELECT expense_id FROM jini.commitment_occurrences")).scalar_one()
    exact = {"amount_xaf": "350000", "rationale": "Loyer corrigé"}
    proposed = _post(office, team.finance, f"/api/expenses/{expense}/corrections", exact)
    assert proposed.status_code == 201, proposed.text
    assert not flagged() and outdated() == [True]  # au Président de décider
    correction = proposed.json()["corrections"][0]["id"]
    approved = office.act(team.president, str(expense), f"corrections/{correction}/approve")
    assert approved.status_code == 200, approved.text
    assert not flagged() and outdated() == []


def test_other_finance_members_are_told_by_mail(
    office: Office,  # noqa: F811
    application: Any,
    app_engine: Engine,
    settings: Any,
    migrator_engine: Engine,
    create_user: Any,
    assign: Any,
) -> None:
    team = office.team
    second = create_user()
    assign(second, function=Function.FINANCE)
    with migrator_engine.begin() as c:
        for sub, email in ((team.finance, "finance"), (second, "seconde")):
            c.execute(
                text(
                    "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                    "SELECT id, 'Ada', 'Fictive', :m FROM jini.users WHERE idp_subject = :s "
                    "ON CONFLICT (user_id) DO UPDATE SET email = EXCLUDED.email"
                ),
                {"m": f"{email}@example.org", "s": sub},
            )
    commitment = _post(office, team.finance, "/api/commitments", _body(office, app_engine)).json()
    sender = MemorySender(settings)
    application.state.mail_sender = sender
    path = f"/api/commitments/{commitment['id']}/amounts"
    fix = {"amount": "350000", "valid_from": commitment["first_due_on"], "rationale": "Erreur"}
    _post(office, team.finance, path, fix)
    assert sender.sent == []  # aucune dépense créée : personne à déranger
    generate_expenses(
        app_engine, MemorySender(settings), team.clock.now, lead_days=15, settings=settings
    )
    _post(office, team.finance, path, {**fix, "amount": "360000"})
    assert [m.recipients for m in sender.sent] == [("seconde@example.org",)]
    assert "360" not in sender.sent[0].text


def test_suspended_or_stopped_commitments_generate_nothing(
    office: Office,  # noqa: F811
    app_engine: Engine,
    settings: Any,
) -> None:
    team = office.team
    commitment = _post(office, team.finance, "/api/commitments", _body(office, app_engine)).json()
    path = f"/api/commitments/{commitment['id']}/status"
    assert (
        _post(office, team.finance, path, {"action": "suspend", "reason": "x"}).status_code == 422
    )
    suspended = _post(office, team.finance, path, {"action": "suspend", "reason": "Bureau fermé"})
    assert suspended.json()["status"] == "suspended"
    sender = MemorySender(settings)
    at = team.clock.now + timedelta(days=10)
    assert generate_expenses(app_engine, sender, at, lead_days=15, settings=settings) == 0
    stopped = _post(office, team.finance, path, {"action": "stop", "reason": "Bail résilié"})
    assert stopped.json()["status"] == "stopped"
    resumed = _post(office, team.finance, path, {"action": "resume", "reason": "Erreur"})
    assert resumed.status_code == 409  # un arrêt est définitif


def test_the_referent_answers_still_useful(
    office: Office,  # noqa: F811
    app_engine: Engine,
    settings: Any,
    migrator_engine: Engine,
) -> None:
    team = office.team
    deadline = local_day(team.clock.now) + timedelta(days=10)
    body = _body(
        office,
        app_engine,
        first_due_on=local_day(team.clock.now).isoformat(),
        termination_deadline=deadline.isoformat(),
        reminder_days=30,
    )
    commitment = _post(office, team.finance, "/api/commitments", body).json()
    assert commitment["renewal_deadline"] == deadline.isoformat()
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "SELECT id, 'Eli', 'Fictif', 'referent@example.org' FROM jini.users "
                "WHERE idp_subject = :s ON CONFLICT (user_id) DO UPDATE SET email = EXCLUDED.email"
            ),
            {"s": team.employee},
        )
    sender = MemorySender(settings)
    assert ask_still_useful(app_engine, sender, team.clock.now) == 1
    assert ask_still_useful(app_engine, sender, team.clock.now) == 0  # une fois par date limite
    assert [m.recipients for m in sender.sent] == [("referent@example.org",)]
    client, _ = team.as_(team.employee)
    tasks = [t["kind"] for t in client.get("/api/todo").json()["tasks"]]
    assert "commitment_renewal" in tasks
    path = f"/api/commitments/{commitment['id']}/renewal"
    refused = _post(office, team.finance, path, {"answer": "no", "reason": "Plus utile"})
    assert refused.status_code == 403 and _code(refused) == "renewal_referent_only"
    hidden = _post(office, office.other, path, {"answer": "yes"})
    assert hidden.status_code == 404
    assert _post(office, team.employee, path, {"answer": "no"}).status_code == 422
    answered = _post(office, team.employee, path, {"answer": "no", "reason": "Plus utile"})
    assert answered.status_code == 200, answered.text
    assert answered.json()["status"] == "stopped"
    assert _post(office, team.employee, path, {"answer": "yes"}).status_code == 409


def test_commitments_are_append_only(
    office: Office,  # noqa: F811
    app_engine: Engine,
) -> None:
    _post(office, office.team.finance, "/api/commitments", _body(office, app_engine))
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.commitments SET name = 'x'",
            "DELETE FROM jini.commitments",
            "UPDATE jini.commitment_amounts SET amount_xaf = 1",
            "DELETE FROM jini.commitment_events",
        ):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(statement))
            c.rollback()
