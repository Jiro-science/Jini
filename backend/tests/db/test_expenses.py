"""Dépenses (SPEC §6.C, §5.3) : saisie, périmètre, circuit, refus motivé, chaîne, notifications."""

import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import file_samples as samples
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from jini.capital.service import make_effective, objection_period
from jini.dates import local_day
from jini.expenses.service import remind_missing_receipts
from jini.files.storage import MemoryFileStore
from jini.identity.roles import Function
from jini.mail import MemorySender
from jini.monthly.service import months
from jini.policies import closing

from .capital_support import (
    MESSAGING_TABLES,
    Team,
    _act,
    _code,
    _propose,
    _register,
    _subscription,
    together,
)


class Office:
    """Deux pôles : « Ops » (responsable + employé) et « Tech » (un autre employé)."""

    def __init__(self, team: Team, engine: Engine, create_user: Any, assign: Any) -> None:
        self.team = team
        self.head = create_user()
        self.other = create_user()
        assign(self.head, function=Function.DEPARTMENT_HEAD)
        assign(self.other, function=Function.EMPLOYEE)
        with engine.begin() as c:
            self.ops, self.tech = (
                str(
                    c.execute(
                        text(
                            "INSERT INTO jini.departments (code, name) VALUES (:c, :n) RETURNING id"
                        ),
                        {"c": f"{name[:3]}-{uuid.uuid4().hex[:8]}", "n": name},
                    ).scalar_one()
                )
                for name in ("Ops", "Tech")
            )
            for sub, department in (
                (self.head, self.ops),
                (team.employee, self.ops),
                (self.other, self.tech),
            ):
                c.execute(
                    text(
                        "UPDATE jini.function_assignments SET department_id = :d "
                        "WHERE user_id = (SELECT id FROM jini.users WHERE idp_subject = :s)"
                    ),
                    {"d": department, "s": sub},
                )
        client, csrf = team.as_(team.finance)
        response = client.post("/api/expenses/categories", json={"name": "Transport"}, headers=csrf)
        assert response.status_code == 201, response.text
        self.category = response.json()["id"]

    def submit(self, sub: str, department: str | None = None, **extra: Any) -> Any:
        client, csrf = self.team.as_(sub)
        body = {
            "department_id": department or self.ops,
            "category_id": self.category,
            "amount": "25000",
            "currency": "XAF",
            "spent_on": "2026-11-10",
            "description": "Taxi pour le rendez-vous client",
            "rationale": "Rendez-vous chez le partenaire",
            "paid_by": "employee",
        }
        return client.post("/api/expenses", json={**body, **extra}, headers=csrf)

    def act(self, sub: str, expense: str, action: str, reason: str | None = None) -> Any:
        client, csrf = self.team.as_(sub)
        body = {"reason": reason} if reason is not None else None
        return client.post(f"/api/expenses/{expense}/{action}", json=body, headers=csrf)

    def ids(self, sub: str) -> set[str]:
        client, _ = self.team.as_(sub)
        return {e["id"] for e in client.get("/api/expenses").json()["expenses"]}


@pytest.fixture
def office(team: Team, migrator_engine: Engine, create_user: Any, assign: Any) -> Iterator[Office]:
    def wipe() -> None:
        with migrator_engine.begin() as c:
            for table in (
                *MESSAGING_TABLES,
                # Un document partagé avec un pôle le retient.
                "vault_audiences",
                "notice_acknowledgements",
                "asset_confirmations",
                "asset_files",
                "asset_assignments",
                "asset_states",
                "assets",
                "expense_request_reminders",
                "expense_request_files",
                "expense_request_installments",
                "expense_request_events",
                "budget_alerts",
                "department_budgets",
                "commitment_reminders",
                "commitment_occurrences",
                "commitment_events",
                "commitment_amounts",
                "commitments",
                "expense_correction_decisions",
                "expense_corrections",
                "expense_payments",
                "payout_methods",
                "expense_reminders",
                "expense_events",
                "expense_files",
                "expenses",
                "expense_requests",
                "external_payee_events",
                "external_payee_methods",
                "external_payees",
                "expense_categories",
                "objective_events",
                "objective_items",
                "objective_departments",
                "objectives",
            ):
                c.execute(text(f"DELETE FROM jini.{table}"))  # noqa: S608 (nom fixe)

    wipe()
    built = Office(team, migrator_engine, create_user, assign)
    yield built
    wipe()
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "UPDATE jini.function_assignments SET department_id = NULL "
                "WHERE department_id IN (:a, :b)"
            ),
            {"a": built.ops, "b": built.tech},
        )
        c.execute(
            text("DELETE FROM jini.departments WHERE id IN (:a, :b)"),
            {"a": built.ops, "b": built.tech},
        )


def test_expenses_require_a_session(client: TestClient) -> None:
    assert client.get("/api/expenses").status_code == 401
    assert client.post("/api/expenses", json={}).status_code in (401, 403)


def test_external_shareholder_has_no_access(office: Office) -> None:
    client, _ = office.team.as_(office.team.associate)
    assert client.get("/api/expenses").status_code == 403


def test_below_threshold_one_validation(office: Office) -> None:
    # Seuil de 1 000 000 XAF (ADR-0031) : en dessous ou égal, le responsable suffit.
    expense = office.submit(office.team.employee, amount="1000000").json()["id"]
    assert office.act(office.head, expense, "approve").json()["status"] == "approved"


def test_full_circuit_with_two_validations(office: Office, migrator_engine: Engine) -> None:
    team = office.team
    response = office.submit(team.employee, amount="1000001")
    assert response.status_code == 201, response.text
    expense = response.json()
    assert expense["status"] == "submitted" and expense["mine"] and not expense["can_decide"]
    # Au-dessus du seuil : responsable du pôle, puis Président.
    assert _code(office.act(team.president, expense["id"], "approve")) == "expense_approved_refused"
    assert office.act(team.employee, expense["id"], "approve").status_code == 403
    first = office.act(office.head, expense["id"], "approve")
    assert first.status_code == 200 and first.json()["status"] == "partially_approved"
    assert office.act(office.head, expense["id"], "approve").status_code == 403
    second = office.act(team.president, expense["id"], "approve")
    assert second.status_code == 200 and second.json()["status"] == "approved"
    with migrator_engine.connect() as c:
        chained = c.execute(
            text(
                "SELECT count(*) FROM jini.audit_events "
                "WHERE chain = 'validations' AND resource_id = :e"
            ),
            {"e": expense["id"]},
        ).scalar_one()
    assert chained == 2


def test_rejection_requires_a_reason(office: Office) -> None:
    expense = office.submit(office.team.employee).json()["id"]
    assert office.act(office.head, expense, "reject").status_code == 422
    assert office.act(office.head, expense, "reject", "  ").status_code == 422
    refused = office.act(office.head, expense, "reject", "Pas de justificatif")
    assert refused.status_code == 200
    assert refused.json()["status"] == "rejected"
    assert refused.json()["rejection_reason"] == "Pas de justificatif"
    assert office.act(office.team.president, expense, "approve").status_code == 403


def test_head_author_goes_to_finance(office: Office) -> None:
    expense = office.submit(office.head).json()["id"]
    assert office.act(office.head, expense, "approve").status_code == 403
    assert office.act(office.team.finance, expense, "approve").status_code == 200


def test_perimeter(office: Office) -> None:
    team = office.team
    mine = office.submit(team.employee).json()["id"]
    theirs = office.submit(office.other, department=office.tech).json()["id"]
    assert office.ids(team.employee) == {mine}
    assert office.ids(office.other) == {theirs}
    assert office.ids(office.head) == {mine}  # son pôle seulement
    assert office.ids(team.president) == office.ids(team.founder) == {mine, theirs}
    # Hors périmètre : introuvable, pas « refusé ».
    assert office.act(office.head, theirs, "approve").status_code == 404
    assert office.act(office.other, mine, "approve").status_code == 403  # pas de permission


def test_submission_scope_and_validation(office: Office, migrator_engine: Engine) -> None:
    team = office.team
    assert _code(office.submit(team.employee, department=office.tech)) == "department_refused"
    assert office.submit(team.finance, department=office.tech).status_code == 201
    assert _code(office.submit(team.employee, category_id=str(uuid.uuid4()))) == (
        "category_not_found"
    )
    assert _code(office.submit(team.employee, spent_on="2099-01-01")) == "expense_in_future"
    assert office.submit(team.employee, amount="0").status_code == 422
    eur = office.submit(team.employee, amount="100", currency="EUR").json()
    assert eur["amount_xaf"] == "65596"
    with migrator_engine.connect() as c:
        file_id = c.execute(text("SELECT gen_random_uuid()")).scalar_one()
    assert _code(office.submit(team.employee, file_ids=[str(file_id)])) == "file_not_found"


def test_categories_are_managed_by_finance(office: Office) -> None:
    client, csrf = office.team.as_(office.team.employee)
    assert (
        client.post("/api/expenses/categories", json={"name": "Repas"}, headers=csrf).status_code
        == 403
    )
    client, csrf = office.team.as_(office.team.finance)
    again = client.post("/api/expenses/categories", json={"name": "Transport"}, headers=csrf)
    assert _code(again) == "category_exists"


def test_blocked_without_eligible_validator(
    office: Office, application: Any, settings: Any, migrator_engine: Engine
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
            {"s": office.team.president},
        )
        # Seul membre de la finance, auteur d'une dépense d'un pôle sans responsable.
    response = office.submit(office.team.finance, department=office.tech)
    assert response.json()["status"] == "blocked"
    assert ("presidente@example.org",) in [m.recipients for m in sender.sent]
    assert all("25" not in m.text for m in sender.sent)  # aucun montant dans le mail


def test_append_only(office: Office, app_engine: Engine) -> None:
    office.submit(office.team.employee)
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.expenses SET amount_xaf = 1",
            "DELETE FROM jini.expenses",
            "DELETE FROM jini.expense_events",
        ):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(statement))
            c.rollback()


def _upload(office: Office, sub: str) -> str:
    client, csrf = office.team.as_(sub)
    response = client.post(
        "/api/files",
        content=samples.PDF,
        headers={
            **csrf,
            "X-File-Name": "recu.pdf",
            "Content-Type": "application/octet-stream",
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_receipt_added_after_submission(office: Office, application: Any, settings: Any) -> None:
    application.state.file_store = MemoryFileStore()
    team = office.team
    expense = office.submit(team.employee).json()["id"]
    mine = _upload(office, team.employee)
    other = _upload(office, office.head)
    client, csrf = team.as_(team.employee)
    path = f"/api/expenses/{expense}/files"
    assert _code(client.post(path, json={"file_ids": [other]}, headers=csrf)) == "file_not_found"
    added = client.post(path, json={"file_ids": [mine]}, headers=csrf)
    assert added.status_code == 200 and added.json()["files"] == 1
    # Seul l'auteur ajoute un justificatif ; pour un autre, la dépense est introuvable.
    head, head_csrf = team.as_(office.head)
    assert head.post(path, json={"file_ids": [other]}, headers=head_csrf).status_code == 404


def test_missing_receipt_reminders(
    office: Office, app_engine: Engine, migrator_engine: Engine, settings: Any
) -> None:
    team = office.team
    with migrator_engine.begin() as c:
        for sub, email in ((team.employee, "eli@example.org"), (office.head, "rui@example.org")):
            c.execute(
                text(
                    "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                    "SELECT id, 'Pré', 'Nom', :e FROM jini.users WHERE idp_subject = :s "
                    "ON CONFLICT (user_id) DO UPDATE SET email = :e"
                ),
                {"s": sub, "e": email},
            )
    expense = office.submit(team.employee).json()["id"]
    refused = office.submit(team.employee).json()["id"]
    office.act(office.head, refused, "reject", "Doublon de la précédente")
    sender = MemorySender(settings)
    start = datetime.now(UTC)

    def run(days: int) -> list[tuple[str, ...]]:
        sender.sent.clear()
        remind_missing_receipts(
            app_engine,
            sender,
            start + timedelta(days=days),
            author_days=3,
            validator_days=7,
            limit=Decimal(1_000_000),
        )
        return sorted(m.recipients for m in sender.sent)

    assert run(1) == []
    assert run(3) == [("eli@example.org",)]  # l'auteur, une fois
    assert run(4) == []
    assert run(7) == [("eli@example.org",), ("rui@example.org",)]  # auteur et valideur attendu
    assert run(8) == []
    assert all("25" not in m.text for m in sender.sent)
    with migrator_engine.connect() as c:
        stages = (
            c.execute(text("SELECT expense_id::text FROM jini.expense_reminders")).scalars().all()
        )
    assert refused not in stages and expense in stages


def _todo(office: Office, sub: str) -> list[str]:
    client, _ = office.team.as_(sub)
    return sorted(t["kind"] for t in client.get("/api/todo").json()["tasks"])


def test_todo_lists_expense_tasks(office: Office) -> None:
    team = office.team
    expense = office.submit(team.employee, amount="2000000").json()["id"]
    # L'auteur : son justificatif manque ; le responsable : une dépense à valider.
    assert "expense_receipt_missing" in _todo(office, team.employee)
    assert "expense_validate" not in _todo(office, team.employee)
    assert "expense_validate" in _todo(office, office.head)
    assert "expense_validate" not in _todo(office, team.president)
    office.act(office.head, expense, "approve")
    assert "expense_validate" not in _todo(office, office.head)
    assert "expense_validate" in _todo(office, team.president)
    office.act(team.president, expense, "reject", "Hors budget du pôle")
    assert "expense_receipt_missing" not in _todo(office, team.employee)
    assert "expense_validate" not in _todo(office, team.president)


def test_external_shareholder_sees_totals_and_large_expenses_only(
    office: Office, app_engine: Engine, settings: Any
) -> None:
    from jini.capital.service import make_effective, objection_period

    from .capital_support import _act as capital_act

    team = office.team
    # L'associé extérieur n'a de droits qu'avec une action effective (RG-02).
    shareholder = _register(team, app_engine, team.associate, "external_shareholder")
    movement = _propose(team, _subscription(shareholder)).json()["id"]
    capital_act(team, team.president, movement, "validate")
    period = objection_period(settings.capital_objection_days)
    make_effective(app_engine, team.clock.now + period.initial, period)
    team.clock.advance(days=8)
    team.clients.clear()  # sessions expirées : on se reconnecte
    small = office.submit(team.employee, amount="200000").json()["id"]
    large = office.submit(team.employee, amount="6000000").json()["id"]
    pending = office.submit(team.employee, amount="9000000").json()["id"]
    office.act(office.head, small, "approve")
    office.act(office.head, large, "approve")
    office.act(team.president, large, "approve")
    assert pending  # non approuvée : ni dans les totaux, ni en détail
    client, _ = team.as_(team.associate)
    assert client.get("/api/expenses").status_code == 403
    view = client.get("/api/expenses/summary")
    assert view.status_code == 200, view.text
    body = view.json()
    assert body["threshold_xaf"] == "5000000"
    assert sum(int(line["total_xaf"]) for line in body["totals"]) == 6_200_000
    assert [e["amount_xaf"] for e in body["large"]] == ["6000000"]
    assert set(body["large"][0]) == {
        "spent_on",
        "department",
        "category",
        "amount_xaf",
        "description",
        "rationale",
    }  # ni auteur, ni justificatif
    # Les autres rôles n'ont pas cette vue (ils ont la liste détaillée selon leur périmètre).
    employee, _ = team.as_(team.employee)
    assert employee.get("/api/expenses/summary").status_code == 403


# --- Paiement par la finance (SPEC §6.C) ---


def _pay(office: Office, sub: str, expense: str, **body: Any) -> Any:
    client, csrf = office.team.as_(sub)
    payload = {"paid_on": "2026-11-12", **body}
    return client.post(f"/api/expenses/{expense}/pay", json=payload, headers=csrf)


def test_finance_pays_an_approved_expense_once(
    office: Office, application: Any, settings: Any, migrator_engine: Engine
) -> None:
    team = office.team
    sender = MemorySender(settings)
    application.state.mail_sender = sender
    expense = office.submit(team.employee).json()["id"]
    # Pas encore approuvée : rien à payer.
    early = _pay(office, team.finance, expense)
    assert early.status_code == 403 and _code(early) == "expense_paid_refused"
    approved = office.act(office.head, expense, "approve").json()
    assert approved["payment_status"] == "to_pay" and approved["can_settle"] is False
    assert "expense_pay" in _todo(office, team.finance)
    assert "expense_pay" not in _todo(office, team.employee)
    # L'auteur et le responsable n'ont pas la permission ; la finance paie.
    assert _pay(office, team.employee, expense).status_code == 403
    assert _pay(office, office.head, expense).status_code == 403
    future = _pay(office, team.finance, expense, paid_on="2099-01-01")
    assert _code(future) == "expense_paid_on_future"
    paid = _pay(office, team.finance, expense, reference="VIR-2026-0042")
    assert paid.status_code == 200, paid.text
    assert paid.json()["payment_status"] == "paid" and paid.json()["paid_on"] == "2026-11-12"
    # Une seule fois ; l'annulation après paiement est refusée aussi.
    assert _pay(office, team.finance, expense).status_code == 409
    again = office.act(team.finance, expense, "cancel", "Erreur de saisie")
    assert again.status_code == 409
    assert "expense_pay" not in _todo(office, team.finance)
    # L'auteur voit que sa dépense est payée, sans la référence du virement.
    client, _ = team.as_(team.employee)
    mine = client.get("/api/expenses").json()["expenses"][0]
    assert mine["payment_status"] == "paid" and "reference" not in mine
    with migrator_engine.begin() as c:
        actions = [
            r[0]
            for r in c.execute(
                text(
                    "SELECT action FROM jini.audit_events "
                    "WHERE action = 'expense.paid' AND resource_id = :e"
                ),
                {"e": expense},
            )
        ]
    assert actions == ["expense.paid"]


def test_cancel_requires_a_reason(office: Office) -> None:
    team = office.team
    expense = office.submit(team.employee).json()["id"]
    office.act(office.head, expense, "approve")
    assert office.act(team.finance, expense, "cancel", "x").status_code == 422
    cancelled = office.act(team.finance, expense, "cancel", "Fournisseur remboursé autrement")
    assert cancelled.status_code == 200, cancelled.text
    body = cancelled.json()
    assert body["payment_status"] == "cancelled"
    assert body["cancel_reason"] == "Fournisseur remboursé autrement"


def test_finance_never_pays_its_own_expense(
    office: Office, application: Any, settings: Any, migrator_engine: Engine
) -> None:
    team = office.team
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
    # Le seul membre de la finance avance une dépense du pôle Ops ; le responsable approuve.
    expense = office.submit(team.finance).json()["id"]
    approved = office.act(office.head, expense, "approve").json()
    assert approved["payment_status"] == "blocked"
    assert ("presidente@example.org",) in [m.recipients for m in sender.sent]
    refused = _pay(office, team.finance, expense)
    assert refused.status_code == 403 and _code(refused) == "expense_paid_refused"
    assert "expense_pay" not in _todo(office, team.finance)


def test_payments_are_append_only(office: Office, app_engine: Engine) -> None:
    team = office.team
    expense = office.submit(team.employee).json()["id"]
    office.act(office.head, expense, "approve")
    assert _pay(office, team.finance, expense).status_code == 200
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.expense_payments SET kind = 'cancelled'",
            "DELETE FROM jini.expense_payments",
        ):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(statement))
            c.rollback()


def test_payment_routes_require_a_session(client: TestClient) -> None:
    some = uuid.uuid4()
    assert client.post(f"/api/expenses/{some}/pay", json={}).status_code in (401, 403)
    assert client.post(f"/api/expenses/{some}/cancel", json={}).status_code in (401, 403)


# --- Correction d'une dépense payée (ADR-0055) ---


def _paid(office: Office, author: str, **extra: Any) -> str:
    expense = str(office.submit(author, **extra).json()["id"])
    office.act(office.head, expense, "approve")
    paid = _pay(office, office.team.finance, expense)
    assert paid.status_code == 200, paid.text
    return expense


def _correct(office: Office, sub: str, expense: str, amount: str, why: str = "Reçu relu") -> Any:
    client, csrf = office.team.as_(sub)
    body = {"amount_xaf": amount, "rationale": why}
    return client.post(f"/api/expenses/{expense}/corrections", json=body, headers=csrf)


def test_finance_corrects_a_paid_expense_and_the_president_decides(
    office: Office, app_engine: Engine
) -> None:
    team = office.team
    expense = _paid(office, team.employee)
    # La finance propose ; ni l'employé, ni le responsable, ni le Président.
    for sub in (team.employee, office.head, team.president):
        assert _correct(office, sub, expense, "30000").status_code == 403
    assert _correct(office, team.finance, expense, "30000", " ").status_code == 422
    assert _correct(office, team.finance, expense, "-1").status_code == 422
    same = _correct(office, team.finance, expense, "25000")
    assert same.status_code == 422 and _code(same) == "expense_correction_same"
    proposed = _correct(office, team.finance, expense, "30000")
    assert proposed.status_code == 201, proposed.text
    body = proposed.json()
    # Rien ne compte avant la validation.
    assert (body["amount_xaf"], body["initial_xaf"]) == ("25000", None)
    assert body["corrections"][0]["difference_xaf"] == "5000"
    assert body["can_correct"] is False
    assert _code(_correct(office, team.finance, expense, "31000")) == "expense_correction_refused"
    path = f"corrections/{body['corrections'][0]['id']}"
    for sub in (team.finance, office.head, team.employee, team.founder):
        assert office.act(sub, expense, f"{path}/approve").status_code == 403
    assert "expense_correction" in _todo(office, team.president)
    assert "expense_correction" not in _todo(office, team.finance)
    approved = office.act(team.president, expense, f"{path}/approve")
    assert approved.status_code == 200, approved.text
    assert (approved.json()["amount_xaf"], approved.json()["initial_xaf"]) == ("30000", "25000")
    assert office.act(team.president, expense, f"{path}/reject", "Trop tard").status_code == 409
    assert "expense_correction" not in _todo(office, team.president)
    # La dépense et son paiement n'ont pas bougé ; les trois écritures sont dans la chaîne.
    with app_engine.connect() as c:
        kept = c.execute(
            text("SELECT amount_xaf FROM jini.expenses WHERE id = :e"), {"e": expense}
        ).scalar_one()
        actions = list(
            c.execute(
                text(
                    "SELECT action FROM jini.audit_events WHERE resource_id = :e "
                    "AND action LIKE 'expense.correction%' ORDER BY occurred_at, action"
                ),
                {"e": expense},
            ).scalars()
        )
    assert int(kept) == 25000
    assert sorted(actions) == ["expense.correction_approved", "expense.correction_proposed"]


def test_a_refused_correction_needs_a_reason_and_changes_nothing(office: Office) -> None:
    team = office.team
    expense = _paid(office, team.employee)
    first = _correct(office, team.finance, expense, "0").json()["corrections"][0]["id"]
    path = f"corrections/{first}/reject"
    assert office.act(team.president, expense, path, "x").status_code == 422
    refused = office.act(team.president, expense, path, "Le reçu dit bien 25 000").json()
    assert refused["amount_xaf"] == "25000" and refused["corrections"][0]["status"] == "rejected"
    # Une autre peut être proposée ensuite.
    assert _correct(office, team.finance, expense, "20000").status_code == 201


def test_a_correction_belongs_to_its_expense(office: Office) -> None:
    team = office.team
    first, second = _paid(office, team.employee), _paid(office, team.employee)
    mine = _correct(office, team.finance, first, "30000").json()["corrections"][0]["id"]
    wrong = office.act(team.president, second, f"corrections/{mine}/approve")
    assert wrong.status_code == 404
    unknown = office.act(team.president, str(uuid.uuid4()), f"corrections/{mine}/approve")
    assert unknown.status_code == 404


def test_only_a_paid_expense_is_corrected_with_a_recent_sign_in(office: Office) -> None:
    team = office.team
    unpaid = office.submit(team.employee).json()["id"]
    office.act(office.head, unpaid, "approve")
    assert _correct(office, team.finance, unpaid, "30000").status_code == 409
    expense = _paid(office, team.employee)
    correction = _correct(office, team.finance, expense, "30000").json()["corrections"][0]["id"]
    team.as_(team.president)
    team.clock.advance(minutes=16)
    late = office.act(team.president, expense, f"corrections/{correction}/approve")
    assert late.status_code == 403 and _code(late) == "reauthentication_required"


def test_the_president_never_validates_a_correction_of_their_own_expense(office: Office) -> None:
    team = office.team
    expense = _paid(office, team.president)
    blocked = _correct(office, team.finance, expense, "30000").json()["corrections"][0]
    assert blocked["status"] == "blocked"
    refused = office.act(team.president, expense, f"corrections/{blocked['id']}/approve")
    assert refused.status_code == 403
    assert "expense_correction" not in _todo(office, team.president)


def test_totals_follow_an_approved_correction(office: Office, settings: Any) -> None:
    team = office.team
    expense = _paid(office, team.employee)

    def spent() -> dict[str, int]:
        client, _ = team.as_(team.finance)
        budgets = client.get("/api/budgets?month=2026-11-01").json()["lines"]
        report = client.get("/api/monthly-report?month=2026-11").json()
        return {
            "budget": sum(int(line["spent_xaf"]) for line in budgets),
            "report": int(report["expenses_xaf"]),
        }

    before = spent()
    correction = _correct(office, team.finance, expense, "20000").json()["corrections"][0]["id"]
    assert spent() == before  # proposée : rien ne bouge
    office.act(team.president, expense, f"corrections/{correction}/approve")
    assert spent() == {k: v - 5000 for k, v in before.items()}


def test_daily_spending_is_never_shown_to_an_external_shareholder(
    office: Office, app_engine: Engine, settings: Any
) -> None:
    """Le total d'un jour peut être une seule dépense : un associé n'a que les totaux (RG-17)."""
    team = office.team
    shareholder = _register(team, app_engine, team.associate, "external_shareholder")
    movement = _propose(team, _subscription(shareholder)).json()["id"]
    assert _act(team, team.president, movement, "validate").status_code == 200
    period = objection_period(settings.capital_objection_days)
    make_effective(app_engine, team.clock.now + period.initial, period)
    _paid(office, team.employee)

    def report(sub: str) -> Any:
        client, _ = team.as_(sub)
        return client.get("/api/monthly-report?month=2026-11").json()

    assert sum(int(d["expenses_xaf"]) for d in report(team.finance)["days"]) == int(
        report(team.finance)["expenses_xaf"]
    )
    assert "2026-11-10" in {d["day"] for d in report(team.finance)["days"]}
    assert int(report(team.associate)["expenses_xaf"]) > 0
    assert report(team.associate)["days"] == []


def test_a_correction_after_closing_counts_in_the_open_month(
    office: Office, app_engine: Engine, settings: Any
) -> None:
    team = office.team
    expense = _paid(office, team.employee)
    team.clock.advance(minutes=60 * 24 * 100)  # le mois de la dépense est clos
    team.clients.clear()  # chacun se reconnecte
    correction = _correct(office, team.finance, expense, "26000").json()["corrections"][0]["id"]
    office.act(team.president, expense, f"corrections/{correction}/approve")
    with Session(app_engine) as db:
        found = months(db, team.clock.now, settings, 1)
    assert int(found[date(2026, 11, 1)].expenses_xaf) == 25000  # figé
    opened = closing.first_open(local_day(team.clock.now), 1)
    assert int(found[opened].expenses_xaf) == 1000
    # Chaque montant compte un jour du mois où il est rattaché.
    for month in (date(2026, 11, 1), opened):
        assert sum(found[month].days.values()) == found[month].expenses_xaf
        assert all(closing.month_start(day) == month for day in found[month].days)


def test_corrections_are_append_only(office: Office, app_engine: Engine) -> None:
    expense = _paid(office, office.team.employee)
    _correct(office, office.team.finance, expense, "30000")
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.expense_corrections SET difference_xaf = 1",
            "DELETE FROM jini.expense_corrections",
            "UPDATE jini.expense_correction_decisions SET kind = 'approved'",
            "DELETE FROM jini.expense_correction_decisions",
        ):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(statement))
            c.rollback()


def test_correction_routes_require_a_session(client: TestClient) -> None:
    base = f"/api/expenses/{uuid.uuid4()}/corrections"
    for path in (base, f"{base}/{uuid.uuid4()}/approve", f"{base}/{uuid.uuid4()}/reject"):
        assert client.post(path, json={}).status_code in (401, 403)


# --- Moyen de remboursement : RIB ou mobile money, saisi par l'employé (ADR-0034) ---

RIB = "GA021 40001 01234567890 12"  # fictif, 23 caractères une fois les espaces retirés


def _payout(office: Office, sub: str, body: dict[str, Any]) -> Any:
    client, csrf = office.team.as_(sub)
    return client.post("/api/me/payout-method", json=body, headers=csrf)


def _emails(migrator_engine: Engine, office: Office) -> None:
    with migrator_engine.begin() as c:
        for sub, email in (
            (office.team.employee, "employe@example.org"),
            (office.team.finance, "finance@example.org"),
        ):
            c.execute(
                text(
                    "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                    "SELECT id, 'Eli', 'Fictif', :m FROM jini.users WHERE idp_subject = :s "
                    "ON CONFLICT (user_id) DO UPDATE SET email = :m"
                ),
                {"m": email, "s": sub},
            )


def test_employee_records_a_bank_account_and_sees_only_its_end(
    office: Office, application: Any, settings: Any, migrator_engine: Engine
) -> None:
    team = office.team
    sender = MemorySender(settings)
    application.state.mail_sender = sender
    _emails(migrator_engine, office)
    created = _payout(office, team.employee, {"kind": "bank", "holder": "Eli Fictif", "rib": RIB})
    assert created.status_code == 201, created.text
    own = created.json()["payout"]
    assert own["kind"] == "bank" and own["ending"] == RIB.replace(" ", "")[-4:]
    assert len(own["ending"]) == 4 and "rib" not in own
    # L'employé et la finance sont prévenus, sans aucun numéro dans le mail.
    recipients = {r for m in sender.sent for r in m.recipients}
    assert {"employe@example.org", "finance@example.org"} <= recipients
    assert all("40001" not in m.text for m in sender.sent)
    # Le journal garde le fait, jamais le RIB. Le code de banque seul (cinq chiffres) se trouve
    # parfois par hasard dans un UUID : on cherche avec ce qui le précède, ou le numéro de compte.
    with migrator_engine.begin() as c:
        logged = c.execute(
            text(
                "SELECT count(*) FROM jini.audit_events "
                "WHERE after::text ~ 'GA021 ?40001|01234567890'"
            )
        ).scalar()
    assert logged == 0


def test_mobile_money_is_normalized_and_checked(office: Office) -> None:
    team = office.team
    ok = _payout(
        office,
        team.employee,
        {
            "kind": "mobile_money",
            "holder": "Eli Fictif",
            "operator": "airtel",
            "phone": "074 12 34 56",
        },
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["payout"]["ending"] == "3456"
    for wrong in (
        {
            "kind": "mobile_money",
            "holder": "Eli Fictif",
            "operator": "orange",
            "phone": "074123456",
        },
        {"kind": "mobile_money", "holder": "Eli Fictif", "operator": "moov", "phone": "12"},
        {"kind": "bank", "holder": "Eli Fictif", "rib": "123"},
        {"kind": "bank", "holder": "Eli Fictif", "rib": RIB, "phone": "074123456"},
    ):
        assert _payout(office, team.employee, wrong).status_code == 422


def test_changing_the_payout_method_needs_a_recent_authentication(office: Office) -> None:
    team = office.team
    client, csrf = team.as_(team.employee)
    team.clock.advance(minutes=16)
    body = {"kind": "bank", "holder": "Eli Fictif", "rib": RIB}
    refused = client.post("/api/me/payout-method", json=body, headers=csrf)
    assert refused.status_code == 403 and _code(refused) == "reauthentication_required"


def test_only_finance_reads_the_full_payout_method(office: Office, migrator_engine: Engine) -> None:
    team = office.team
    _payout(office, team.employee, {"kind": "bank", "holder": "Eli Fictif", "rib": RIB})
    expense = office.submit(team.employee).json()["id"]
    path = f"/api/expenses/{expense}/payout-method"
    for sub in (team.employee, office.head, team.president):
        client, _ = team.as_(sub)
        assert client.get(path).status_code == 403
    client, _ = team.as_(team.finance)
    # Pas encore approuvée : le RIB reste fermé, même à la finance (audit F6).
    assert _code(client.get(path)) == "payout_not_payable"
    office.act(office.head, expense, "approve")
    full = client.get(path)
    assert full.status_code == 200, full.text
    assert full.json()["rib"] == RIB.replace(" ", "")
    with migrator_engine.begin() as c:
        reads = c.execute(
            text(
                "SELECT count(*) FROM jini.audit_events "
                "WHERE action = 'payout_method.read' AND resource_id = :e"
            ),
            {"e": expense},
        ).scalar()
    assert reads == 1
    # Payée : le RIB se referme.
    assert _pay(office, team.finance, expense).status_code == 200
    assert _code(client.get(path)) == "payout_not_payable"
    # Une dépense payée par l'entreprise n'a pas de remboursement ; inconnue : 404.
    company = office.submit(team.employee, paid_by="company").json()["id"]
    assert client.get(f"/api/expenses/{company}/payout-method").status_code == 404
    assert client.get(f"/api/expenses/{uuid.uuid4()}/payout-method").status_code == 404


def test_finance_never_reads_its_own_payout_for_its_expense(office: Office) -> None:
    team = office.team
    _payout(office, team.finance, {"kind": "bank", "holder": "Fia Fictive", "rib": RIB})
    expense = office.submit(team.finance).json()["id"]
    client, _ = team.as_(team.finance)
    response = client.get(f"/api/expenses/{expense}/payout-method")
    assert response.status_code == 403 and _code(response) == "payout_own_expense"


def test_payout_methods_are_append_only_and_need_a_session(
    office: Office, app_engine: Engine, client: TestClient
) -> None:
    _payout(office, office.team.employee, {"kind": "bank", "holder": "Eli Fictif", "rib": RIB})
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.payout_methods SET rib = NULL",
            "DELETE FROM jini.payout_methods",
        ):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(statement))
            c.rollback()
    assert client.get("/api/me/payout-method").status_code == 401
    assert client.post("/api/me/payout-method", json={}).status_code in (401, 403)


def test_an_upcoming_expense_carries_its_due_date(office: Office) -> None:
    team = office.team
    wrong = office.submit(team.employee, spent_on="2026-11-10", due_on="2026-11-01")
    assert wrong.status_code == 422 and _code(wrong) == "expense_due_before"
    upcoming = office.submit(team.employee, spent_on="2026-11-10", due_on="2099-12-31")
    assert upcoming.status_code == 201, upcoming.text
    expense = upcoming.json()["id"]
    approved = office.act(office.head, expense, "approve").json()
    assert approved["due_on"] == "2099-12-31" and approved["payment_status"] == "to_pay"
    late = office.submit(team.employee, spent_on="2026-11-10", due_on="2026-11-10").json()["id"]
    body = office.act(office.head, late, "approve").json()
    assert body["payment_status"] == "overdue"  # l'horloge des tests est après le 10/11/2026


def test_no_payment_without_a_receipt_when_the_rule_is_on(office: Office, application: Any) -> None:
    """« Pas de paiement sans saisie » (lot 3), réglable : justificatif joint avant paiement."""
    team = office.team
    original = application.state.settings
    application.state.settings = original.model_copy(update={"payment_requires_receipt": True})
    try:
        expense = office.submit(team.employee).json()["id"]
        office.act(office.head, expense, "approve")
        refused = _pay(office, team.finance, expense)
        assert refused.status_code == 409 and _code(refused) == "expense_receipt_required"
    finally:
        application.state.settings = original
    assert _pay(office, team.finance, expense).status_code == 200  # règle désactivée


def test_centimes_in_francs_or_an_absurd_date_are_refused(office: Office) -> None:
    """Le franc CFA n'a pas de centimes (RG-58) ; l'euro, si."""
    for amount in ("0.4", "10.55", "1000000.01"):
        refused = office.submit(office.team.employee, amount=amount)
        assert (refused.status_code, _code(refused)) == (422, "amount_centimes")
    assert office.submit(office.team.employee, amount="10.00").status_code == 201
    euros = office.submit(office.team.employee, amount="10.55", currency="EUR")
    assert euros.status_code == 201 and euros.json()["amount_xaf"] == "6920"
    assert office.submit(office.team.employee, spent_on="1900-01-01").status_code == 422


def test_simultaneous_decisions_and_payments_leave_one(office: Office) -> None:
    """Deux personnes, ou deux clics, au même instant (essais du 24/12/2026)."""
    team = office.team
    expense = str(office.submit(team.employee).json()["id"])
    sent = together(lambda: office.act(office.head, expense, "approve"))
    assert sorted(r.status_code for r in sent) == [200, 403, 403, 403]
    sent = together(lambda: _pay(office, team.finance, expense))
    assert [r.status_code for r in sent].count(200) == 1, [r.text for r in sent]
    assert all(r.status_code in (200, 403, 409) for r in sent)
    sent = together(lambda: _correct(office, team.finance, expense, "9000"))
    assert [r.status_code < 300 for r in sent].count(True) == 1, [r.text for r in sent]
    assert all(r.status_code < 500 for r in sent)


def test_the_author_cancels_before_the_validation(
    office: Office, application: Any, migrator_engine: Engine
) -> None:
    team = office.team
    expense = office.submit(team.employee).json()
    assert expense["can_withdraw"] is True
    path = expense["id"]
    # Un pourquoi, et l'auteur seulement ; pour qui ne la voit pas, elle n'existe pas.
    assert office.act(team.employee, path, "withdraw", " ").status_code == 422
    for sub in (office.head, team.finance, team.president):
        assert _code(office.act(sub, path, "withdraw", "Erreur")) == "expense_cancelled_refused"
    assert office.act(office.other, path, "withdraw", "Erreur").status_code == 404

    done = office.act(team.employee, path, "withdraw", "Saisie en double")
    assert done.status_code == 200, done.text
    seen = done.json()
    assert (seen["status"], seen["payment_status"]) == ("cancelled", None)
    assert seen["cancel_reason"] == "Saisie en double" and seen["can_withdraw"] is False
    # Plus rien ne l'attend : ni validation, ni paiement, ni justificatif, ni tâche.
    assert path in office.ids(team.employee)
    assert office.act(office.head, path, "approve").status_code == 403
    assert office.act(team.employee, path, "withdraw", "Encore").status_code == 403
    assert _pay(office, team.finance, path).status_code == 403
    for sub in (team.employee, office.head, team.finance):
        tasks = team.as_(sub)[0].get("/api/todo").json()["tasks"]
        assert path not in {t["resource_id"] for t in tasks}
    with migrator_engine.connect() as c:
        event = c.execute(
            text(
                "SELECT rationale, chain FROM jini.audit_events "
                "WHERE resource_id = :e AND action = 'expense.withdrawn'"
            ),
            {"e": path},
        ).one()
    assert (event.rationale, event.chain) == ("Saisie en double", "validations")


def test_a_validated_expense_is_no_longer_the_authors_to_cancel(office: Office) -> None:
    expense = office.submit(office.team.employee).json()["id"]
    office.act(office.head, expense, "approve")
    late = office.act(office.team.employee, expense, "withdraw", "Trop tard")
    assert _code(late) == "expense_cancelled_refused"


def test_a_validation_and_a_cancellation_do_not_both_pass(office: Office) -> None:
    expense = office.submit(office.team.employee).json()["id"]
    office.team.as_(office.head), office.team.as_(office.team.employee)
    gestures = iter([(office.head, "approve", None), (office.team.employee, "withdraw", "Erreur")])
    lock = threading.Lock()

    def one() -> Any:
        with lock:
            sub, action, reason = next(gestures)
        return office.act(sub, expense, action, reason)

    assert sorted(r.status_code for r in together(one, times=2)) == [200, 403]


def test_validating_several_expenses_leaves_one_event_each(
    office: Office, app_engine: Engine
) -> None:
    """Une bonne, la sienne, une au-dessus du seuil, une hors de portée : seule la première passe,
    les autres disent pourquoi (ADR-0062)."""
    team = office.team
    first, second = (office.submit(team.employee).json()["id"] for _ in range(2))
    own = office.submit(office.head).json()["id"]
    big = office.submit(team.employee, amount="2000000").json()["id"]
    elsewhere = office.submit(office.other, office.tech).json()["id"]
    unknown = str(uuid.uuid4())
    client, csrf = team.as_(office.head)
    listed = {e["id"]: e["can_group"] for e in client.get("/api/expenses").json()["expenses"]}
    assert listed == {first: True, second: True, own: False, big: False}

    asked = {"expense_ids": [first, own, big, elsewhere, unknown, second, first]}
    done = client.post("/api/expenses/approvals", json=asked, headers=csrf)
    assert done.status_code == 200, done.text
    assert done.json()["approved"] == [first, second]
    reasons = {r["id"]: r["reason"] for r in done.json()["refused"]}
    assert set(reasons) == {own, big, elsewhere, unknown}
    assert "seuil" in reasons[big]
    # Hors de sa portée : la même réponse qu'une dépense qui n'existe pas.
    assert reasons[elsewhere] == reasons[unknown]
    with app_engine.connect() as c:
        events = c.execute(
            text(
                "SELECT resource_id::text FROM jini.audit_events WHERE action = 'expense.approved' "
                "AND resource_id::text = ANY(:ids)"
            ),
            {"ids": [first, second, own, big, elsewhere]},
        ).scalars()
        assert sorted(events) == sorted([first, second])
    # Une seconde fois : plus rien à valider, rien en double.
    again = client.post("/api/expenses/approvals", json=asked, headers=csrf).json()
    assert again["approved"] == []


def test_the_task_says_enough_to_decide(office: Office) -> None:
    office.submit(office.team.employee)
    client, _ = office.team.as_(office.head)
    [task] = [t for t in client.get("/api/todo").json()["tasks"] if t["kind"] == "expense_validate"]
    assert set(task["expense"]) == {"description", "author", "department", "amount_xaf", "files"}
    assert (task["expense"]["department"], task["expense"]["files"]) == ("Ops", 0)
    # L'auteur ne reçoit rien à décider.
    own = office.team.as_(office.team.employee)[0].get("/api/todo").json()["tasks"]
    assert all(t["expense"] is None for t in own)
