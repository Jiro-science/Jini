"""Demandes de dépense (#249, ADR-0066) : les cas du ticket, le périmètre et les coordonnées.

Les numéros entre crochets sont ceux des 22 cas de figure du ticket (§3)."""

from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from jini.audit.verify import verify_all
from jini.budgets.service import alert_budgets
from jini.dates import local_day
from jini.expense_requests.service import follow_up
from jini.expenses.service import remind_missing_receipts
from jini.files.storage import MemoryFileStore
from jini.identity.roles import Function
from jini.mail import MemorySender

from .capital_support import _code, together
from .test_expenses import Office, _upload
from .test_expenses import office as office

RIB = "GA21 4000 3000 0123 4567 890"
RIB_23 = "GA214000300001234567890"
OTHER_RIB = "GA214000300009999999999"
BANK = {"kind": "bank", "holder": "Sofratel Libreville", "rib": RIB}


class Desk:
    """Un pôle, ses demandes et la finance."""

    def __init__(self, office: Office, engine: Engine) -> None:
        self.office, self.team, self.engine = office, office.team, engine
        self.employee, self.head = office.team.employee, office.head
        self.finance, self.president = office.team.finance, office.team.president

    @property
    def today(self) -> date:
        return local_day(self.team.clock.now)

    def day(self, days: int) -> str:
        return (self.today + timedelta(days=days)).isoformat()

    def uid(self, sub: str) -> str:
        return self.team.user_id(self.engine, sub)

    def post(self, sub: str, path: str, body: dict[str, Any] | None = None) -> Any:
        client, csrf = self.team.as_(sub)
        return client.post(f"/api{path}", json=body, headers=csrf)

    def get(self, sub: str, path: str) -> Any:
        return self.team.as_(sub)[0].get(f"/api{path}")

    def ask(self, sub: str | None = None, **extra: Any) -> Any:
        body = {
            "department_id": self.office.ops,
            "category_id": self.office.category,
            "description": "Deux ordinateurs portables",
            "rationale": "Remplacer les postes en panne",
            "amount": "100000",
            "wanted_on": self.day(10),
            "funding": "company",
        }
        return self.post(sub or self.employee, "/expense-requests", {**body, **extra})

    def one(self, sub: str | None = None, **extra: Any) -> dict[str, Any]:
        response = self.ask(sub, **extra)
        assert response.status_code == 201, response.text
        found: dict[str, Any] = response.json()["requests"][0]
        return found

    def granted(self, sub: str | None = None, **extra: Any) -> str:
        """Une demande accordée par le responsable du pôle."""
        created = self.one(sub, **extra)
        done = self.act(self.head, created["id"], "approve")
        assert done.status_code == 200, done.text
        return str(created["id"])

    def act(self, sub: str, request: str, action: str, **body: Any) -> Any:
        return self.post(sub, f"/expense-requests/{request}/{action}", body)

    def pay(self, request: str, amount: str, sub: str | None = None, **extra: Any) -> Any:
        paid = {"paid_on": self.day(0), "means": extra.pop("means", "transfer")}
        body = {"amount": amount, "spent_on": self.day(0), "pay": paid, **extra}
        return self.post(sub or self.finance, f"/expense-requests/{request}/pay", body)

    def see(self, request: str, sub: str | None = None) -> dict[str, Any]:
        found = self.get(sub or self.finance, "/expense-requests").json()["requests"]
        return next(r for r in found if r["id"] == request)

    def ids(self, sub: str) -> set[str]:
        return {r["id"] for r in self.get(sub, "/expense-requests").json()["requests"]}

    def tasks(self, sub: str) -> set[str]:
        return {t["kind"] for t in self.get(sub, "/todo").json()["tasks"]}

    def budget(self, amount: int, month: date | None = None) -> None:
        response = self.post(
            self.finance,
            "/budgets",
            {
                "department_id": self.office.ops,
                "month": (month or self.today).replace(day=1).isoformat(),
                "amount_xaf": amount,
                "rationale": "Budget du mois",
            },
        )
        assert response.status_code == 201, response.text

    def line(self, month: str | None = None) -> dict[str, Any]:
        found = self.get(self.finance, f"/budgets?month={month or self.day(0)}").json()["lines"]
        return next(x for x in found if x["department_id"] == self.office.ops)

    def payee(self, sub: str | None = None, **extra: Any) -> dict[str, Any]:
        body = {"name": "Sofratel", "kind": "company", "payout": BANK, **extra}
        response = self.post(sub or self.employee, "/expense-payees", body)
        assert response.status_code == 201, response.text
        found: dict[str, Any] = response.json()
        return found

    def verify(self, payee: str, sub: str | None = None) -> Any:
        by = sub or self.finance
        method = self.get(by, f"/expense-payees/{payee}/payout").json().get("method_id")
        return self.post(by, f"/expense-payees/{payee}/verify", {"method_id": method})

    def later(self, **duration: float) -> None:
        """Le temps passe : chacun se reconnecte."""
        self.team.clock.advance(**duration)
        self.team.clients.clear()


@pytest.fixture
def desk(office: Office, migrator_engine: Engine, application: Any) -> Iterator[Desk]:
    application.state.file_store = MemoryFileStore()
    yield Desk(office, migrator_engine)
    with migrator_engine.begin() as c:
        c.execute(text("DELETE FROM jini.setting_changes"))


def money(value: Any) -> int:
    return int(Decimal(value))


# --- Du début à la fin ---


def test_a_company_paid_on_invoice_ends_in_the_assets(desk: Desk, app_engine: Engine) -> None:
    """[1] [12] [19] Fournisseur société : vérifié avant d'être payé ; le réel plus bas libère le
    reste ; la fiche de patrimoine reprend la dépense sans la compter deux fois."""
    payee = desk.payee()
    assert payee["status"] == "to_verify"
    request = desk.granted(payee_id=payee["id"], durable=True)
    assert desk.see(request)["left_xaf"] == "100000"
    # Sans rappel, une demande accordée resterait oubliée de la finance.
    assert "expense_request_pay" in desk.tasks(desk.finance)
    assert "expense_request_pay" not in desk.tasks(desk.employee) | desk.tasks(desk.head)
    assert desk.see(request)["pay_by"] is not None
    assert desk.see(request, desk.employee)["pay_by"] is None
    invoice = _upload(desk.office, desk.employee)
    added = desk.act(
        desk.employee,
        request,
        "expenses",
        amount="90000",
        spent_on=desk.day(0),
        file_ids=[invoice],
    )
    assert added.status_code == 201, added.text
    assert "expense_request_pay" not in desk.tasks(desk.finance)
    expense = added.json()["payments"][0]
    assert (expense["status"], added.json()["status"]) == ("to_pay", "paying")
    pay = {"paid_on": desk.day(0), "reference": "VIR-1", "means": "transfer"}
    refused = desk.post(desk.finance, f"/expenses/{expense['expense_id']}/pay", pay)
    assert _code(refused) == "payee_to_verify"
    assert "payee_verify" in desk.tasks(desk.finance)
    assert desk.verify(payee["id"]).json()["status"] == "verified"
    paid = desk.post(desk.finance, f"/expenses/{expense['expense_id']}/pay", pay)
    assert paid.status_code == 200, paid.text
    assert paid.json()["means"] == "transfer" and paid.json()["status"] == "approved"
    # Sans second circuit : personne n'a eu la dépense à valider.
    assert "expense_validate" not in desk.tasks(desk.head)
    closed = desk.act(desk.finance, request, "close")
    assert closed.status_code == 200, closed.text
    view = closed.json()
    assert (view["status"], view["paid_xaf"], view["left_xaf"]) == ("closed", "90000", "0")
    assert view["can_make_asset"] is True
    asset = {
        "name": "Deux ordinateurs",
        "category": "Informatique",
        "department_id": desk.office.ops,
        "origin": "purchase",
        "acquired_on": desk.day(0),
        "rationale": "Remplacer les postes en panne",
        "request_id": request,
    }
    made = desk.post(desk.finance, "/assets", asset)
    assert made.status_code == 201, made.text
    assert made.json()["expense_id"] == expense["expense_id"]
    shown = desk.get(desk.finance, "/assets").json()["assets"][0]
    assert (money(shown["value_xaf"]), shown["files"]) == (90000, 1)
    assert _code(desk.post(desk.finance, "/assets", asset)) == "expense_request_linked"
    assert desk.see(request)["can_make_asset"] is False
    with app_engine.connect() as c:
        assert all(chain.ok for chain in verify_all(c))


def test_an_advance_with_money_left(desk: Desk) -> None:
    """[4] [22] Avance avant une mission, justifiée ensuite, reste rendu."""
    request = desk.granted(funding="advance", amount="200000", description="Mission Port-Gentil")
    assert "expense_advance_pay" in desk.tasks(desk.finance)
    # Personne d'autre que la finance ne verse, et un reçu n'est pas attendu avant l'achat.
    body = {"amount": "200000", "spent_on": desk.day(0)}
    assert _code(desk.act(desk.employee, request, "expenses", **body)) == (
        "expense_request_pay_refused"
    )
    paid = desk.pay(request, "200000", means="mobile_money")
    assert paid.status_code == 201, paid.text
    assert (paid.json()["status"], paid.json()["left_xaf"]) == ("to_justify", "0")
    assert not {"expense_receipt_missing", "expense_advance_justify"} & desk.tasks(desk.employee)
    desk.later(days=10)
    assert "expense_advance_justify" in desk.tasks(desk.employee)
    spent = {"spent_xaf": "150000", "purchased_on": desk.day(0)}
    assert _code(desk.act(desk.employee, request, "justify", **spent)) == "receipt_required"
    spent["file_ids"] = [_upload(desk.office, desk.employee)]
    assert _code(desk.act(desk.finance, request, "justify", **spent)) == "justify_refused"
    done = desk.act(desk.employee, request, "justify", **spent)
    assert done.status_code == 200, done.text
    assert done.json()["to_return_xaf"] == "50000"
    assert "expense_advance_return" in desk.tasks(desk.finance)
    assert _code(desk.act(desk.finance, request, "close")) == "expense_request_close_refused"
    back = desk.act(desk.finance, request, "return", returned_on=desk.day(0), reference="ESP-3")
    assert back.status_code == 200, back.text
    assert (back.json()["paid_xaf"], back.json()["to_return_xaf"]) == ("150000", "0")
    assert _code(desk.act(desk.finance, request, "return", returned_on=desk.day(0))) == (
        "return_refused"
    )
    # Le retour ne demande aucune décision au Président et baisse aussitôt la dépense.
    expense = desk.get(desk.finance, "/expenses").json()["expenses"][0]
    assert (expense["amount_xaf"], expense["initial_xaf"]) == ("150000", "200000")
    assert "expense_correction" not in desk.tasks(desk.president)
    assert "expense_request_close" in desk.tasks(desk.finance)
    assert desk.act(desk.finance, request, "close").json()["status"] == "closed"


def test_an_advance_that_was_not_enough(desk: Desk) -> None:
    """[4, variante] Il en manquait : la finance complète par un versement lié."""
    request = desk.granted(funding="advance", amount="100000")
    assert desk.pay(request, "100000").status_code == 201
    receipt = _upload(desk.office, desk.employee)
    done = desk.act(
        desk.employee,
        request,
        "justify",
        spent_xaf="105000",
        purchased_on=desk.day(0),
        file_ids=[receipt],
    )
    assert done.json()["missing_xaf"] == "5000"
    assert "expense_advance_complete" in desk.tasks(desk.finance)
    assert _code(desk.act(desk.finance, request, "close")) == "expense_request_close_refused"
    assert _code(desk.pay(request, "5000")) == "expense_request_pay_refused"  # pourquoi exigé
    more = desk.pay(request, "5000", rationale="Taxi du retour")
    assert more.status_code == 201, more.text
    assert more.json()["payments"][1]["files"] == 1  # les reçus suivent le complément
    assert desk.act(desk.finance, request, "close").json()["paid_xaf"] == "105000"


def test_an_unjustified_advance_stays_open(
    desk: Desk, app_engine: Engine, settings: Any, migrator_engine: Engine
) -> None:
    """[22] Rappels comptés depuis la date de l'achat ; visible de la finance et des fondateurs."""
    request = desk.granted(funding="advance", wanted_on=desk.day(5))
    assert desk.pay(request, "100000").status_code == 201
    emails(desk, migrator_engine)
    sender = MemorySender(settings)

    def run() -> int:
        sender.sent.clear()
        remind_missing_receipts(
            app_engine,
            sender,
            desk.team.clock.now,
            author_days=3,
            validator_days=7,
            limit=Decimal(1_000_000),
        )
        return len(sender.sent)

    desk.later(days=7)
    assert run() == 0  # deux jours après l'achat, sept après le versement
    desk.later(days=1)
    assert run() == 1  # l'auteur
    desk.later(days=4)
    assert run() == 2  # l'auteur et la finance
    for sub in (desk.finance, desk.team.founder, desk.president):
        assert desk.see(request, sub)["status"] == "to_justify"
    refused = desk.act(desk.finance, request, "close", reason="Jamais rendue")
    assert _code(refused) == "expense_request_close_refused"


def test_an_employee_pays_then_is_reimbursed(desk: Desk) -> None:
    """[3] Billet d'avion, remboursé sur le moyen saisi par l'employé."""
    request = desk.granted(funding="refund", description="Billet d'avion pour Franceville")
    ticket = _upload(desk.office, desk.employee)
    added = desk.act(
        desk.employee, request, "expenses", amount="98000", spent_on=desk.day(0), file_ids=[ticket]
    )
    assert added.status_code == 201, added.text
    expense = added.json()["payments"][0]["expense_id"]
    assert desk.post(
        desk.employee, "/me/payout-method", {**BANK, "holder": "Eli Fictif"}
    ).is_success
    payout = desk.get(desk.finance, f"/expenses/{expense}/payout-method")
    assert payout.json()["rib"] == RIB_23
    assert desk.get(desk.head, f"/expenses/{expense}/payout-method").status_code == 403
    pay = {"paid_on": desk.day(0)}
    assert desk.post(desk.finance, f"/expenses/{expense}/pay", pay).status_code == 200


def test_deposit_then_balance_and_several_purchases(desk: Desk) -> None:
    """[5] [6] Acompte 40 % puis solde 60 %, réservés chacun à sa date ; plafond du total."""
    first, second = desk.day(1), desk.day(45)
    plan = [{"due_on": first, "percent": 40}, {"due_on": second, "percent": 60}]
    created = desk.one(amount="300000", installments=plan)
    assert [money(i["amount_xaf"]) for i in created["installments"]] == [120000, 180000]
    assert desk.act(desk.head, created["id"], "approve").status_code == 200
    month = {}
    for day in {first[:7], second[:7]}:
        month[day] = money(desk.line(f"{day}-01")["engaged_xaf"])
    assert month[second[:7]] == 180000 and sum(month.values()) == 300000
    for amount in ("120000", "90000", "90000"):
        assert desk.pay(created["id"], amount).status_code == 201
    view = desk.see(created["id"])
    assert (view["paid_xaf"], view["left_xaf"], len(view["payments"])) == ("300000", "0", 3)
    # Des justificatifs manquent : pas encore clôturable.
    assert view["status"] == "to_justify"


def test_installments_are_checked(desk: Desk) -> None:
    def plan(*parts: tuple[int, int]) -> Any:
        rows = [{"due_on": desk.day(days), "percent": share} for days, share in parts]
        return _code(desk.ask(installments=rows))

    assert plan((1, 60), (30, 40)) == "installments_refused"  # acompte au-delà de 50 %
    assert plan((1, 40), (30, 50)) == "installments_refused"
    assert plan((30, 40), (1, 60)) == "installments_refused"
    uneven = [{"due_on": desk.day(1), "percent": 33}, {"due_on": desk.day(2), "percent": 67}]
    parts = desk.one(amount="100001", installments=uneven)["installments"]
    assert [money(p["amount_xaf"]) for p in parts] == [33000, 67001]


def test_a_subscription_becomes_a_commitment(desk: Desk) -> None:
    """[7] L'accord crée l'engagement récurrent, et rien d'autre à payer ici."""
    created = desk.one(description="Logiciel de comptabilité", periodicity="monthly")
    done = desk.act(desk.head, created["id"], "approve").json()
    assert done["status"] == "closed" and done["commitment_id"]
    commitment = desk.get(desk.finance, "/commitments").json()["commitments"][0]
    assert commitment["id"] == done["commitment_id"]
    assert (commitment["name"], commitment["periodicity"]) == (
        "Logiciel de comptabilité",
        "monthly",
    )
    assert money(commitment["amounts"][0]["amount_xaf"]) == 100000
    assert desk.line()["engaged_xaf"] == "0"
    assert desk.ask(periodicity="monthly", funding="advance").status_code == 422


def test_euros_card_and_cash(desk: Desk) -> None:
    """[8] [9] [10] Licence en euros au taux fixe, carte de l'entreprise, espèces avec reçu."""
    licence = desk.granted(amount="100", currency="EUR", description="Licence annuelle")
    view = desk.see(licence)
    assert (view["amount_original"], view["amount_xaf"]) == ("100.00", "65596")
    paid = desk.pay(licence, "99.50", means="card")
    assert paid.json()["payments"][0]["means"] == "card"
    assert paid.json()["paid_xaf"] == "65268"
    water = desk.granted(amount="5000", description="Eau pour le bureau")
    receipt = _upload(desk.office, desk.finance)
    cash = desk.pay(water, "4500", means="cash", file_ids=[receipt])
    assert (cash.json()["status"], cash.json()["payments"][0]["files"]) == ("paying", 1)
    assert desk.ask(amount="10.55").status_code == 422  # pas de centimes en XAF


# --- Accord ---


def test_someone_linked_to_the_payee_never_decides(desk: Desk) -> None:
    """[11] Le responsable du pôle est lié au bénéficiaire : la finance, et il ne paie pas non
    plus."""
    link = {"conflict_id": desk.uid(desk.head), "conflict_reason": "Société de son frère"}
    created = desk.one(**link)
    assert _code(desk.act(desk.head, created["id"], "approve")) == "expense_request_approve_refused"
    assert "expense_request_validate" not in desk.tasks(desk.head)
    assert desk.act(desk.finance, created["id"], "approve").json()["status"] == "approved"
    link = {"conflict_id": desk.uid(desk.finance), "conflict_reason": "Société de son conjoint"}
    other = desk.granted(**link)
    assert _code(desk.pay(other, "1000")) == "expense_paid_refused"
    assert desk.ask(conflict_id=desk.uid(desk.head)).status_code == 422  # dire quel lien


def test_the_president_steps_in_when_the_finance_is_in_conflict(desk: Desk) -> None:
    link = {"conflict_id": desk.uid(desk.finance), "conflict_reason": "Même famille"}
    created = desk.one(desk.head, **link)
    # Le demandeur est le responsable, la finance est écartée : reste le Président.
    assert desk.act(desk.president, created["id"], "approve").json()["status"] == "approved"


def test_refusal_then_a_new_request(desk: Desk) -> None:
    """[14] Refus motivé ; pas d'accord à un autre montant : on redemande."""
    created = desk.one(amount="700000")
    assert desk.post(desk.head, f"/expense-requests/{created['id']}/reject", {}).status_code == 422
    refused = desk.act(desk.head, created["id"], "reject", reason="500 000 au maximum")
    assert refused.json()["status"] == "rejected"
    assert refused.json()["steps"][-1]["reason"] == "500 000 au maximum"
    assert _code(desk.act(desk.head, created["id"], "approve")) == "expense_request_approve_refused"
    assert desk.see(desk.granted(amount="500000"))["status"] == "approved"


def test_cancelling_before_and_after_a_payment(desk: Desk) -> None:
    """[15] Le demandeur annule tant que rien n'est payé ; ses versements en attente s'arrêtent."""
    request = desk.granted()
    invoice = _upload(desk.office, desk.employee)
    body = {"amount": "40000", "spent_on": desk.day(0), "file_ids": [invoice]}
    expense = desk.act(desk.employee, request, "expenses", **body).json()["payments"][0]
    assert _code(desk.act(desk.head, request, "withdraw", reason="Plus utile")) == (
        "expense_request_withdraw_refused"
    )
    done = desk.act(desk.employee, request, "withdraw", reason="Plus utile")
    assert done.json()["status"] == "cancelled"
    path = f"/expenses/{expense['expense_id']}/pay"
    assert desk.post(desk.finance, path, {"paid_on": desk.day(0)}).status_code == 403
    assert desk.line()["spent_xaf"] == "0"
    second = desk.granted()
    assert desk.pay(second, "40000").status_code == 201
    refused = desk.act(desk.employee, second, "withdraw", reason="Plus utile")
    assert _code(refused) == "expense_request_withdraw_refused"


def test_beyond_the_budget_the_president_decides_too(desk: Desk) -> None:
    """[16] Sous le seuil, mais au-delà du budget du mois : deux validations, demandes et dépenses
    déjà payées (RG-61)."""
    desk.budget(150000)
    room = desk.get(
        desk.employee, f"/expense-requests/room?department_id={desk.office.ops}&month={desk.day(0)}"
    )
    assert (room.json()["budget_xaf"], room.json()["left_xaf"]) == ("150000", "150000")
    first = desk.one(wanted_on=desk.day(0))
    assert first["over_budget"] is False
    # Ce qui attend compte déjà : deux petites demandes ne passent pas chacune sous la limite.
    second = desk.one(wanted_on=desk.day(0))
    assert second["over_budget"] is True
    half = desk.act(desk.head, second["id"], "approve")
    assert half.json()["status"] == "partially_approved"
    assert "expense_request_validate" in desk.tasks(desk.president)
    assert desk.act(desk.president, second["id"], "approve").json()["status"] == "approved"
    # Payer d'abord ne contourne rien.
    already = desk.office.submit(desk.employee, spent_on=desk.day(0)).json()
    assert already["over_budget"] is True
    half = desk.office.act(desk.head, already["id"], "approve").json()
    assert half["status"] == "partially_approved"
    group = desk.post(desk.head, "/expenses/approvals", {"expense_ids": [already["id"]]})
    assert group.json()["approved"] == []
    # Un pôle sans budget : aucun effet.
    free = desk.office.submit(desk.office.other, desk.office.tech, spent_on=desk.day(0)).json()
    assert free["over_budget"] is False


def test_simultaneous_requests_never_share_the_last_francs(desk: Desk) -> None:
    desk.budget(100000)
    desk.team.as_(desk.employee)
    found = together(lambda: desk.ask(wanted_on=desk.day(0)))
    beyond = sorted(r.json()["requests"][0]["over_budget"] for r in found)
    assert beyond == [False, True, True, True]


def test_two_departments_make_two_linked_requests(desk: Desk) -> None:
    """[17] Chaque pôle accorde sa part ; le seuil regarde le total."""
    share = {"department_id": desk.office.tech, "amount": "400000"}
    created = desk.ask(amount="1200000", share=share).json()["requests"]
    assert [money(r["amount_xaf"]) for r in created] == [800000, 400000]
    assert created[0]["shared_with"] == [created[1]["id"]]
    assert created[1]["shared_with"] == [created[0]["id"]]
    # 800 000 seul passerait sous le million : le partage n'évite pas le Président.
    half = desk.act(desk.head, created[0]["id"], "approve")
    assert half.json()["status"] == "partially_approved"
    # Le pôle Tech n'a pas de responsable : la finance.
    assert _code(desk.act(desk.head, created[1]["id"], "approve")) is not None
    assert desk.act(desk.finance, created[1]["id"], "approve").status_code == 200


def test_an_emergency_already_paid_is_a_plain_expense(desk: Desk) -> None:
    """[18] « J'ai déjà payé » : l'existant, sans demande."""
    expense = desk.office.submit(desk.employee).json()
    assert expense["request_id"] is None and expense["status"] == "submitted"
    assert desk.ids(desk.finance) == set()
    assert _code(desk.ask(wanted_on=desk.day(-1))) == "wanted_in_past"


def test_linked_to_an_objective_and_a_program(desk: Desk) -> None:
    """[20] Objectif, programme et poste : choisis parmi ce que la personne voit."""
    objective = desk.post(
        desk.president,
        "/objectives",
        {
            "title": "Équiper les équipes",
            "rationale": "Travailler sans panne",
            "confidentiality": "all",
            "owner_id": desk.uid(desk.president),
            "department_ids": [],
            "priority": "medium",
        },
    )
    assert objective.status_code == 201, objective.text
    program = desk.post(
        desk.finance,
        "/capital/programs",
        {
            "name": "Ouverture de Port-Gentil",
            "rationale": "Nouvelle ville",
            "phases": [{"name": "Matériel", "rationale": "Équiper l'agence"}],
        },
    )
    assert program.status_code == 201, program.text
    choices = desk.get(desk.finance, "/expense-requests/choices").json()
    chosen = {
        "objective_id": choices["objectives"][0]["id"],
        "program_id": choices["programs"][0]["id"],
        "phase_id": choices["programs"][0]["phases"][0]["id"],
    }
    created = desk.one(desk.finance, **chosen)
    assert (created["objective"], created["program"], created["phase"]) == (
        "Équiper les équipes",
        "Ouverture de Port-Gentil",
        "Matériel",
    )
    # Un employé ne voit pas les programmes du capital : ni proposés, ni acceptés.
    assert desk.get(desk.employee, "/expense-requests/choices").json()["programs"] == []
    assert _code(desk.ask(program_id=chosen["program_id"])) == "program_not_found"


# --- Marge et surplus ---


def test_a_higher_price_within_then_beyond_the_margin(desk: Desk) -> None:
    """[13] Dans la marge : un pourquoi. Au-delà : un surplus repasse par le circuit."""
    request = desk.granted()
    assert _code(desk.pay(request, "108000")) == "expense_request_pay_refused"
    assert desk.pay(request, "108000", rationale="Prix monté").status_code == 201
    second = desk.granted()
    assert _code(desk.pay(second, "130000", rationale="Prix monté")) == (
        "expense_request_pay_refused"
    )
    asked = desk.act(desk.employee, second, "surplus", amount="30000", rationale="Prix monté")
    assert asked.status_code == 201, asked.text
    surplus = asked.json()["surpluses"][0]
    assert surplus["status"] == "submitted" and asked.json()["granted_xaf"] == "100000"
    again = desk.act(desk.employee, second, "surplus", amount="1000", rationale="Encore")
    assert _code(again) == "surplus_refused"
    assert desk.act(desk.head, surplus["id"], "approve").json()["status"] == "approved"
    assert desk.see(second)["granted_xaf"] == "130000"
    receipt = _upload(desk.office, desk.finance)
    assert desk.pay(second, "130000", file_ids=[receipt]).status_code == 201
    assert desk.act(desk.finance, second, "close").json()["surpluses"][0]["status"] == "closed"


def test_a_surplus_is_judged_on_the_total(desk: Desk) -> None:
    """Un gros achat découpé en surplus n'évite pas la seconde validation."""
    request = desk.granted(amount="900000")
    asked = desk.act(desk.employee, request, "surplus", amount="200000", rationale="Prix monté")
    surplus = asked.json()["surpluses"][0]["id"]
    half = desk.act(desk.head, surplus, "approve")
    assert half.json()["status"] == "partially_approved"


def test_simultaneous_payments_stay_under_the_ceiling(desk: Desk) -> None:
    request = desk.granted()
    desk.team.as_(desk.finance)
    found = together(lambda: desk.pay(request, "60000"))
    assert sorted(r.status_code for r in found) == [201, 409, 409, 409]
    assert desk.see(request)["paid_xaf"] == "60000"


def test_simultaneous_approvals_leave_one(desk: Desk) -> None:
    created = desk.one()
    desk.team.as_(desk.head)
    found = together(lambda: desk.act(desk.head, created["id"], "approve"))
    assert sorted(r.status_code for r in found) == [200, 403, 403, 403]


# --- Le temps qui passe ---


def emails(desk: Desk, engine: Engine) -> None:
    with engine.begin() as c:
        for name in ("employee", "head", "finance", "president"):
            c.execute(
                text(
                    "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                    "SELECT id, 'Eli', 'Fictif', :m FROM jini.users WHERE idp_subject = :s "
                    "ON CONFLICT (user_id) DO UPDATE SET email = :m"
                ),
                {"m": f"{name}@example.org", "s": getattr(desk, name)},
            )


def test_expiry_and_extension(
    desk: Desk, app_engine: Engine, migrator_engine: Engine, settings: Any
) -> None:
    """[21] Rappel sept jours avant, expiration, puis prolongation par un valideur."""
    request = desk.granted(wanted_on=desk.day(0))
    emails(desk, migrator_engine)
    sender = MemorySender(settings)

    def run() -> list[str]:
        sender.sent.clear()
        follow_up(app_engine, sender, desk.team.clock.now, settings)
        return sorted(m.recipients[0].split("@")[0] for m in sender.sent)

    assert run() == []
    desk.later(days=83)
    assert run() == ["employee"]
    assert run() == []  # une seule fois
    assert "expense_request_expiring" in desk.tasks(desk.employee)
    desk.later(days=8)
    assert desk.see(request)["status"] == "expired"
    assert set(run()) >= {"employee", "head"}
    assert run() == []
    assert desk.line()["engaged_xaf"] == "0"
    assert _code(desk.pay(request, "1000")) == "expense_request_pay_refused"
    refused = desk.act(desk.employee, request, "extend", reason="Encore utile")
    assert refused.status_code == 403
    again = desk.act(desk.head, request, "extend", reason="Livraison en retard")
    assert again.status_code == 200, again.text
    assert (again.json()["status"], again.json()["until"]) == ("approved", desk.day(90))
    assert _code(desk.act(desk.head, request, "extend", reason="Encore")) == (
        "expense_request_extend_refused"
    )
    with migrator_engine.connect() as c:
        actions = c.execute(
            text("SELECT action FROM jini.audit_events WHERE resource_id = :r ORDER BY sequence"),
            {"r": request},
        ).scalars()
        assert list(actions) == [
            f"expense_request.{step}" for step in ("submitted", "approved", "expired", "extended")
        ]


def test_an_advance_not_paid_the_day_before(
    desk: Desk, app_engine: Engine, migrator_engine: Engine, settings: Any
) -> None:
    """[22] Le demandeur et la finance sont prévenus, une fois."""
    desk.granted(funding="advance", wanted_on=desk.day(3))
    emails(desk, migrator_engine)
    sender = MemorySender(settings)
    follow_up(app_engine, sender, desk.team.clock.now + timedelta(days=1), settings)
    assert sender.sent == []
    for _ in range(2):
        follow_up(app_engine, sender, desk.team.clock.now + timedelta(days=2), settings)
    assert sorted(m.recipients[0] for m in sender.sent) == [
        "employee@example.org",
        "finance@example.org",
    ]


def test_budget_alerts_count_what_is_engaged(
    desk: Desk, app_engine: Engine, migrator_engine: Engine, settings: Any
) -> None:
    desk.budget(120000)
    desk.granted(wanted_on=desk.day(0))
    line = desk.line()
    assert (line["spent_xaf"], line["engaged_xaf"], line["level"]) == ("0", "100000", "warning")
    emails(desk, migrator_engine)
    sender = MemorySender(settings)
    assert alert_budgets(app_engine, sender, desk.team.clock.now, settings) == 1


def test_paid_part_moves_from_engaged_to_spent(desk: Desk) -> None:
    desk.budget(500000)
    request = desk.granted(wanted_on=desk.day(0))
    receipt = _upload(desk.office, desk.finance)
    assert desk.pay(request, "30000", file_ids=[receipt]).status_code == 201
    line = desk.line()
    assert (line["spent_xaf"], line["engaged_xaf"]) == ("30000", "70000")
    assert desk.act(desk.finance, request, "close").status_code == 200
    line = desk.line()
    assert (line["spent_xaf"], line["engaged_xaf"]) == ("30000", "0")


def test_settings_of_the_president_apply(desk: Desk) -> None:
    for key, value in (
        ("expense_request_margin_percent", "0"),
        ("expense_request_expiry_days", "0"),
        ("expense_request_deposit_max_percent", "30"),
    ):
        changed = desk.post(
            desk.president,
            "/settings",
            {"key": key, "value": value, "rationale": "Essai du réglage"},
        )
        assert changed.is_success, changed.text
    request = desk.granted()
    assert desk.see(request)["until"] is None
    assert _code(desk.pay(request, "100001", rationale="Prix monté")) == (
        "expense_request_pay_refused"
    )
    plan = [{"due_on": desk.day(1), "percent": 40}, {"due_on": desk.day(9), "percent": 60}]
    assert _code(desk.ask(installments=plan)) == "installments_refused"


# --- Périmètre ---


def test_who_sees_a_request(desk: Desk) -> None:
    request = desk.granted(beneficiary_id=desk.uid(desk.office.other))
    for sub in (
        desk.employee,
        desk.head,
        desk.finance,
        desk.president,
        desk.team.founder,
        desk.office.other,  # la demande est pour lui
    ):
        assert request in desk.ids(sub)
    private = desk.granted()
    assert private not in desk.ids(desk.office.other)
    assert desk.get(desk.team.associate, "/expense-requests").status_code == 403


def test_out_of_reach_means_not_found(desk: Desk) -> None:
    request = desk.granted()
    stranger = desk.office.other
    paid = {"amount": "1000", "spent_on": desk.day(0)}
    for action, body in (
        ("withdraw", {"reason": "Pour voir"}),
        ("expenses", paid),
        ("justify", {"spent_xaf": "1", "purchased_on": desk.day(0)}),
        ("surplus", {"amount": "1000", "rationale": "Pour voir"}),
    ):
        assert desk.act(stranger, request, action, **body).status_code == 404, action
    assert desk.get(stranger, f"/expense-requests/{request}/files").status_code == 404
    # Ces gestes demandent d'abord la permission du rôle.
    for action in ("approve", "reject", "extend", "pay", "return", "close"):
        assert desk.act(stranger, request, action, reason="Pour voir").status_code == 403, action
    # Le fondateur voit tout, mais ne valide ni ne paie.
    founder = desk.team.founder
    waiting = desk.one()["id"]
    assert _code(desk.act(founder, waiting, "approve")) == "expense_request_approve_refused"
    assert desk.pay(request, "1000", founder).status_code == 403


def test_only_for_ones_own_department(desk: Desk) -> None:
    refused = desk.ask(department_id=desk.office.tech)
    assert _code(refused) == "department_refused"
    path = f"/expense-requests/room?department_id={desk.office.tech}&month={desk.day(0)}"
    assert desk.get(desk.employee, path).status_code == 403


def test_quotes_and_receipts_follow_the_request(desk: Desk) -> None:
    quote = _upload(desk.office, desk.employee)
    other = _upload(desk.office, desk.head)
    assert _code(desk.ask(file_ids=[other])) == "file_not_found"
    request = desk.one(file_ids=[quote])["id"]
    files = desk.get(desk.head, f"/expense-requests/{request}/files").json()["files"]
    assert [f["id"] for f in files] == [quote]
    path = f"/expense-requests/{request}/files/{quote}/link"
    link = desk.post(desk.head, path)
    assert link.status_code == 200, link.text
    client, _ = desk.team.as_(desk.head)
    assert client.get(link.json()["url"]).status_code == 200
    assert desk.post(desk.office.other, path).status_code == 404
    assert (
        desk.post(desk.head, f"/expense-requests/{request}/files/{other}/link").status_code == 404
    )


def test_an_asset_never_opens_a_request_out_of_reach(desk: Desk) -> None:
    """Déclarer un bien ne donne pas les justificatifs d'une demande qu'on ne voit pas."""
    assert desk.post(
        desk.president,
        "/settings",
        {"key": "asset_managers", "value": "everyone_declares", "rationale": "Essai du périmètre"},
    ).is_success
    request = desk.granted(durable=True)
    receipt = _upload(desk.office, desk.finance)
    assert desk.pay(request, "100000", file_ids=[receipt]).status_code == 201
    body = {
        "name": "Ordinateurs",
        "category": "Informatique",
        "department_id": desk.office.ops,
        "origin": "purchase",
        "acquired_on": desk.day(0),
        "rationale": "Pour voir",
        "request_id": request,
    }
    assert _code(desk.post(desk.finance, "/assets", body)) == "expense_request_open"
    assert desk.act(desk.finance, request, "close").status_code == 200
    refused = desk.post(desk.office.other, "/assets", body)
    assert _code(refused) == "expense_request_not_found"


def test_nobody_pays_themselves(desk: Desk, create_user: Any, assign: Any) -> None:
    created = desk.one(desk.finance)
    assert desk.act(desk.head, created["id"], "approve").status_code == 200
    assert _code(desk.pay(created["id"], "1000")) == "expense_paid_refused"
    second = create_user()
    assign(second, function=Function.FINANCE)
    assert desk.pay(created["id"], "1000", second).status_code == 201
    # Demandée pour un membre de la finance : ni lui, ni sa clôture.
    benefit = desk.granted(beneficiary_id=desk.uid(second))
    assert _code(desk.pay(benefit, "1000", second)) == "expense_paid_refused"
    assert desk.pay(benefit, "1000").status_code == 201


# --- Bénéficiaires extérieurs ---


def test_bank_details_are_for_the_finance_only(desk: Desk, migrator_engine: Engine) -> None:
    """[2] Prestataire personne : le nom pour tous, les coordonnées pour la finance, à la demande
    et avec une trace."""
    payee = desk.payee(name="Awa Fictive", kind="person", contact="+241 77 00 00 00")
    request = desk.granted(payee_id=payee["id"])
    for sub in (desk.employee, desk.head, desk.president, desk.team.founder):
        shown = desk.get(sub, "/expense-requests").text
        assert "Awa Fictive" in shown
        assert RIB_23 not in shown and "77 00" not in shown and "Sofratel Libreville" not in shown
        assert desk.get(sub, f"/expense-payees/{payee['id']}/payout").status_code == 403
    assert RIB_23 not in desk.get(desk.employee, "/expense-payees").text
    full = desk.get(desk.finance, f"/expense-payees/{payee['id']}/payout").json()
    assert (full["payout"]["rib"], full["contact"]) == (RIB_23, "+241 77 00 00 00")
    with migrator_engine.connect() as c:
        rows = c.execute(
            text("SELECT action, after::text FROM jini.audit_events WHERE resource_id = :p"),
            {"p": payee["id"]},
        ).all()
    assert "external_payee.payout_method_read" in {action for action, _ in rows}
    assert not any(RIB_23 in (after or "") for _, after in rows)
    # Vérifié et sans demande en cours : plus rien à y lire.
    assert desk.verify(payee["id"]).status_code == 200
    assert desk.act(desk.employee, request, "withdraw", reason="Plus utile").status_code == 200
    closed = desk.get(desk.finance, f"/expense-payees/{payee['id']}/payout")
    assert _code(closed) == "payout_not_payable"


def test_a_changed_bank_account_is_verified_again(
    desk: Desk, application: Any, settings: Any, migrator_engine: Engine
) -> None:
    """Arnaque au faux RIB : prévenir la finance et le Président, et tout arrêter."""
    payee = desk.payee()["id"]
    assert desk.verify(payee).status_code == 200
    request = desk.granted(payee_id=payee)
    emails(desk, migrator_engine)
    sender = application.state.mail_sender = MemorySender(settings)
    new = {**BANK, "rib": OTHER_RIB}
    path = f"/expense-payees/{payee}/payout-method"
    assert _code(desk.post(desk.head, path, new)) == "payee_change_refused"
    changed = desk.post(desk.employee, path, new)
    assert changed.json()["status"] == "to_verify"
    assert sorted(m.recipients[0] for m in sender.sent) == [
        "finance@example.org",
        "president@example.org",
    ]
    assert all(OTHER_RIB not in m.text and "Sofratel" not in m.text for m in sender.sent)
    receipt = _upload(desk.office, desk.finance)
    assert _code(desk.pay(request, "100000", file_ids=[receipt])) == "payee_to_verify"
    assert desk.see(request)["paid_xaf"] == "0"  # rien n'est resté du versement refusé
    # Ce que la finance a relu n'est plus ce qui est enregistré.
    assert _code(desk.post(desk.finance, f"/expense-payees/{payee}/verify", {})) == "payee_changed"
    assert desk.verify(payee).status_code == 200
    assert desk.pay(request, "100000", file_ids=[receipt]).status_code == 201
    desk.team.clock.advance(minutes=40)
    late = desk.post(desk.employee, path, BANK)
    assert _code(late) == "reauthentication_required"


def test_nobody_verifies_what_they_typed(desk: Desk, create_user: Any, assign: Any) -> None:
    payee = desk.payee(desk.finance)["id"]
    assert _code(desk.verify(payee)) == "payee_verify_refused"
    second = create_user()
    assign(second, function=Function.FINANCE)
    assert desk.verify(payee, second).json()["status"] == "verified"


def test_payees_are_unique_and_archived_never_deleted(desk: Desk) -> None:
    payee = desk.payee()["id"]
    twice = desk.post(desk.employee, "/expense-payees", {"name": "SOFRATEL", "kind": "company"})
    assert _code(twice) == "payee_exists"
    request = desk.granted(payee_id=payee)
    path = f"/expense-payees/{payee}/archive"
    assert desk.post(desk.employee, path, {"reason": "Doublon"}).status_code == 403
    assert _code(desk.post(desk.finance, path, {"reason": "Doublon"})) == "payee_in_use"
    assert desk.act(desk.employee, request, "withdraw", reason="Plus utile").status_code == 200
    assert desk.post(desk.finance, path, {"reason": "Doublon"}).json()["status"] == "archived"
    assert desk.get(desk.employee, "/expense-payees").json()["payees"] == []
    assert _code(desk.ask(payee_id=payee)) == "payee_not_found"
    assert desk.payee()["id"] != payee


@pytest.mark.parametrize(
    "payout",
    [
        {"kind": "bank", "holder": "Sofratel", "rib": "123"},
        {"kind": "mobile_money", "holder": "Awa Fictive", "operator": "orange", "phone": "077"},
        {"kind": "bank", "holder": "Sofratel", "rib": RIB, "phone": "077000000"},
    ],
)
def test_wrong_details_are_refused(desk: Desk, payout: dict[str, Any]) -> None:
    body = {"name": "Sofratel", "kind": "company", "payout": payout}
    assert desk.post(desk.employee, "/expense-payees", body).status_code == 422


# --- Socle ---

TABLES = (
    "external_payees",
    "external_payee_methods",
    "external_payee_events",
    "expense_requests",
    "expense_request_installments",
    "expense_request_files",
    "expense_request_events",
    "expense_request_reminders",
)


@pytest.mark.parametrize("table", TABLES)
def test_append_only(table: str, app_engine: Engine) -> None:
    for statement in (f"DELETE FROM jini.{table}", f"UPDATE jini.{table} SET id = id"):  # noqa: S608
        with app_engine.connect() as c, pytest.raises(DBAPIError, match="permission denied"):
            c.execute(text(statement))


def test_every_route_needs_a_session(client: TestClient) -> None:
    some = "00000000-0000-4000-8000-000000000000"
    for path in ("", "/choices", "/room", f"/{some}/files", "/files/download/x"):
        assert client.get(f"/api/expense-requests{path}").status_code == 401, path
    for action in (
        "surplus",
        "approve",
        "reject",
        "withdraw",
        "extend",
        "expenses",
        "pay",
        "justify",
        "return",
        "close",
        f"files/{some}/link",
    ):
        path = f"/api/expense-requests/{some}/{action}"
        assert client.post(path, json={}).status_code == 401, action
    assert client.post("/api/expense-requests", json={}).status_code == 401
    assert client.get("/api/expense-payees").status_code == 401
    assert client.get(f"/api/expense-payees/{some}/payout").status_code == 401
    for action in ("", f"/{some}/payout-method", f"/{some}/verify", f"/{some}/archive"):
        assert client.post(f"/api/expense-payees{action}", json={}).status_code == 401, action
