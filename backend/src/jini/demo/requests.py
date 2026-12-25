"""Demandes de dépense de la démonstration (#249) : une par cas de figure du ticket, fictives.

Tout passe par l'API, donc par les vraies règles. Seules les demandes d'il y a plusieurs semaines
(expirée, avance jamais justifiée) sont écrites à leur date, comme les dépenses passées."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.demo.seed import Api, Seeder, receipt
from jini.expense_requests.models import ExpenseRequest, ExpenseRequestEvent
from jini.expenses.models import Expense, ExpensePayment
from jini.expenses.service import CHAIN


def day(offset: int) -> str:
    return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()


class Requests:
    def __init__(self, s: Seeder, departments: dict[str, uuid.UUID]) -> None:
        self.s, self.departments = s, departments
        self.finance, self.president = s.as_("finance"), s.as_("president")
        self.employee, self.head = s.as_("salarie"), s.as_("chef-pole")
        self.categories = {c["name"]: c["id"] for c in self.finance.get("/expenses")["categories"]}

    def ask(
        self,
        what: str,
        why: str,
        amount: int | str,
        *,
        by: Api | None = None,
        department: str = "Opérations",
        category: str = "Fournitures de bureau",
        funding: str = "company",
        wanted: int = 7,
        **extra: Any,
    ) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = (by or self.employee).post(
            "/expense-requests",
            {
                "department_id": str(self.departments[department]),
                "category_id": self.categories[category],
                "description": what,
                "rationale": why,
                "amount": str(amount),
                "wanted_on": day(wanted),
                "funding": funding,
                **extra,
            },
        )["requests"]
        return found

    def granted(self, *args: Any, by_whom: Api | None = None, **extra: Any) -> str:
        request = str(self.ask(*args, **extra)[0]["id"])
        view = self.act(by_whom or self.head, request, "approve")
        if view["status"] == "partially_approved":
            # Au-delà du budget du mois ou du seuil.
            self.act(self.president, request, "approve")
        return request

    def act(self, api: Api, request: str, action: str, **body: Any) -> dict[str, Any]:
        view: dict[str, Any] = api.post(f"/expense-requests/{request}/{action}", body)
        return view

    def pay(self, request: str, amount: int | str, means: str = "transfer", **extra: Any) -> None:
        if extra.pop("proof", True):
            extra["file_ids"] = [receipt(self.finance, "Facture", int(float(amount)), day(0))]
        self.act(
            self.finance,
            request,
            "pay",
            amount=str(amount),
            spent_on=day(0),
            pay={"paid_on": day(0), "means": means},
            **extra,
        )

    def payee(self, name: str, kind: str, payout: dict[str, str], verified: bool = True) -> str:
        found = self.employee.post(
            "/expense-payees", {"name": name, "kind": kind, "payout": payout}
        )
        if verified:
            path = f"/expense-payees/{found['id']}"
            method = self.finance.get(f"{path}/payout")["method_id"]
            self.finance.post(f"{path}/verify", {"method_id": method})
        return str(found["id"])

    # --- Payées par l'entreprise ---

    def company(self) -> None:
        shop = self.payee(
            "Bureau Plus (fictif)",
            "company",
            {"kind": "bank", "holder": "Bureau Plus", "rib": "GA214000300001234567890"},
        )
        printer = self.granted(
            "Imprimante de reçus pour le dépôt",
            "Donner un reçu à chaque chauffeur",
            185_000,
            category="Matériel informatique",
            payee_id=shop,
            durable=True,
        )
        # Moins cher que prévu : le reste est libéré.
        self.pay(printer, 172_000)
        self.act(self.finance, printer, "close")
        self.finance.post(
            "/assets",
            {
                "name": "Imprimante de reçus du dépôt",
                "category": "Matériel informatique",
                "department_id": str(self.departments["Opérations"]),
                "origin": "purchase",
                "acquired_on": day(0),
                "rationale": "Donner un reçu à chaque chauffeur",
                "request_id": printer,
            },
        )
        # Une personne, pas encore vérifiée : la finance ne peut pas payer avant.
        plumber = self.payee(
            "Awa Nzamba (fictive)",
            "person",
            {
                "kind": "mobile_money",
                "holder": "Awa Nzamba",
                "operator": "airtel",
                "phone": "+24177000000",
            },
            verified=False,
        )
        self.granted(
            "Réparation du lavabo du dépôt",
            "Fuite signalée par les chauffeurs",
            35_000,
            category="Loyer et charges",
            payee_id=plumber,
        )

        works = self.granted(
            "Aménagement du guichet d'Owendo",
            "Accueillir les chauffeurs à l'abri",
            400_000,
            category="Loyer et charges",
            payee_id=shop,
            installments=[
                {"due_on": day(0), "percent": 40},
                {"due_on": day(30), "percent": 60},
            ],
        )
        self.pay(works, 160_000)
        supplies = self.granted("Fournitures du trimestre", "Carnets, stylos, papier", 90_000)
        for amount in (28_000, 31_000):
            self.pay(supplies, amount)

    def small(self) -> None:
        licence = self.granted(
            "Licence annuelle du logiciel de cartes",
            "Suivre les trajets",
            "120",
            category="Matériel informatique",
            currency="EUR",
        )
        self.pay(licence, "120", means="card")
        self.act(self.finance, licence, "close")
        water = self.granted("Eau pour le bureau", "Une semaine de chaleur", 6_000)
        self.pay(water, 5_500, means="cash")
        self.act(self.finance, water, "close")
        self.granted(
            "Abonnement internet du dépôt",
            "Le réseau mobile coupe trop souvent",
            45_000,
            category="Télécoms et mobile money",
            periodicity="monthly",
        )

    # --- Avances et remboursement ---

    def advances(self) -> None:
        trip = self.granted(
            "Mission à Port-Gentil",
            "Rencontrer les premiers chauffeurs",
            200_000,
            category="Carburant",
            funding="advance",
            wanted=0,
        )
        self.pay(trip, 200_000, means="mobile_money", proof=False)
        self.justify(trip, 164_000)
        self.act(self.finance, trip, "return", returned_on=day(0))
        self.act(self.finance, trip, "close")

        short = self.granted(
            "Tournée des stations de Libreville",
            "Vérifier les terminaux",
            60_000,
            category="Carburant",
            funding="advance",
            wanted=0,
        )
        self.pay(short, 60_000, means="mobile_money", proof=False)
        self.justify(short, 64_500)

        # Accordée, et l'argent aurait dû être versé la veille.
        self.granted(
            "Déplacement à Franceville",
            "Former trois chauffeurs",
            150_000,
            category="Carburant",
            funding="advance",
            wanted=1,
        )
        flight = self.granted(
            "Billet d'avion pour Franceville",
            "Même formation",
            98_000,
            category="Carburant",
            funding="refund",
        )
        ticket = receipt(self.employee, "Billet d'avion", 98_000, day(0))
        self.act(
            self.employee,
            flight,
            "expenses",
            amount="98000",
            spent_on=day(0),
            file_ids=[ticket],
        )

    def justify(self, request: str, spent: int) -> None:
        proof = receipt(self.employee, "Frais de mission", spent, day(0))
        self.act(
            self.employee,
            request,
            "justify",
            spent_xaf=str(spent),
            purchased_on=day(0),
            file_ids=[proof],
        )

    # --- Accords, refus, prix qui changent ---

    def decisions(self) -> None:
        # Le responsable du pôle est lié au vendeur : c'est la finance qui décide.
        self.ask(
            "Location d'une remorque",
            "Déplacer le guichet mobile",
            75_000,
            conflict_id=str(self.s.ids["chef-pole"]),
            conflict_reason="Société de son frère",
        )
        self.ask("Gilets des agents de quai", "Être vus de nuit", 48_000)
        too_much = str(
            self.ask("Tablettes des contrôleurs", "Contrôler sans papier", 700_000)[0]["id"]
        )
        self.act(self.head, too_much, "reject", reason="500 000 au maximum")
        self.granted(
            "Tablettes des contrôleurs, modèle simple",
            "Contrôler sans papier",
            480_000,
            category="Matériel informatique",
        )
        dropped = self.granted("Banderoles du dépôt", "Ouverture du guichet", 40_000)
        self.act(self.employee, dropped, "withdraw", reason="Le fournisseur les offre")

        dearer = self.granted("Pneus de la GR-412-AB", "Usure relevée au contrôle", 120_000)
        self.pay(dearer, 128_000, rationale="Prix monté chez le vendeur")
        beyond = self.granted("Batterie de la GR-118-CD", "Panne au démarrage", 80_000)
        self.act(
            self.employee, beyond, "surplus", amount="25000", rationale="Seul un modèle plus cher"
        )

    def shared(self) -> None:
        # Au-delà du budget du mois : le Président validera aussi, même sous le seuil.
        [mine, other] = self.ask(
            "Campagne d'affichage à Nzeng-Ayong",
            "Faire connaître l'application",
            900_000,
            by=self.s.as_("commercial"),
            department="Commercial",
            category="Marketing",
            wanted=0,
            share={
                "department_id": str(self.departments["Opérations"]),
                "amount": "300000",
            },
        )
        self.act(self.finance, str(mine["id"]), "approve")
        self.act(self.head, str(other["id"]), "approve")

        lead = self.s.as_("fondatrice")
        choices = lead.get("/expense-requests/choices")
        links: dict[str, Any] = {}
        if choices["objectives"]:
            links["objective_id"] = choices["objectives"][0]["id"]
        if choices["programs"]:
            program = choices["programs"][0]
            links |= {"program_id": program["id"], "phase_id": program["phases"][-1]["id"]}
        self.ask(
            "Étude pour agrandir la flotte",
            "Choisir les prochains modèles",
            250_000,
            by=lead,
            department="Direction",
            category="Véhicules",
            **links,
        )

    # --- Il y a plusieurs semaines ---

    def past(self) -> None:
        self.old("Peinture de la façade", 110_000, asked=-110, until=-12)
        late = self.old("Panneau lumineux du guichet", 95_000, asked=-100, until=-3)
        self.act(self.head, str(late), "extend", reason="Le fournisseur livre en retard")
        request = self.old(
            "Avance pour les démarches à la mairie", 55_000, asked=-20, until=70, advance=True
        )
        self.old_payment(request, 55_000, -14)

    def old(
        self, what: str, amount: int, *, asked: int, until: int, advance: bool = False
    ) -> uuid.UUID:
        """Accordée à cette date-là : l'API ne sait pas écrire le passé, à raison."""
        at = datetime.now(UTC) + timedelta(days=asked)
        with Session(self.s.engine) as db, db.begin():
            row = ExpenseRequest(
                department_id=self.departments["Opérations"],
                category_id=uuid.UUID(self.categories["Loyer et charges"]),
                description=what,
                rationale="Demande plus ancienne",
                amount_original=Decimal(amount),
                currency="XAF",
                amount_xaf=Decimal(amount),
                circuit_amount_xaf=Decimal(amount),
                wanted_on=(at + timedelta(days=7)).date(),
                funding="advance" if advance else "company",
                over_budget=False,
                author_id=self.s.ids["salarie"],
                submitted_at=at,
            )
            db.add(row)
            db.flush()
            self.trace(db, row.id, "submitted", "salarie", at)
            db.add(
                ExpenseRequestEvent(
                    request_id=row.id,
                    kind="approved",
                    actor_id=self.s.ids["chef-pole"],
                    until=date.fromisoformat(day(until)),
                    occurred_at=at + timedelta(hours=2),
                )
            )
            self.trace(db, row.id, "approved", "chef-pole", at + timedelta(hours=2))
            return row.id

    def old_payment(self, request: uuid.UUID, amount: int, paid: int) -> None:
        at = datetime.now(UTC) + timedelta(days=paid)
        with Session(self.s.engine) as db, db.begin():
            row = db.scalars(select(ExpenseRequest).where(ExpenseRequest.id == request)).one()
            expense = Expense(
                department_id=row.department_id,
                category_id=row.category_id,
                amount_original=Decimal(amount),
                currency="XAF",
                amount_xaf=Decimal(amount),
                spent_on=at.date(),
                description=row.description,
                rationale=row.rationale,
                paid_by="employee",
                author_id=row.author_id,
                submitted_at=at,
                request_id=row.id,
                purchase_on=row.wanted_on,
            )
            db.add(expense)
            db.flush()
            db.add(
                ExpensePayment(
                    expense_id=expense.id,
                    kind="paid",
                    paid_on=at.date(),
                    means="mobile_money",
                    actor_id=self.s.ids["finance"],
                    occurred_at=at,
                )
            )
            self.trace(db, expense.id, "paid", "finance", at, "expense")

    def trace(
        self,
        db: Session,
        resource: uuid.UUID,
        step: str,
        actor: str,
        at: datetime,
        kind: str = "expense_request",
    ) -> None:
        record_event(
            db,
            category=Category.BUSINESS,
            action=f"{kind}.{step}",
            actor_id=self.s.ids[actor],
            resource_type=kind,
            resource_id=resource,
            occurred_at=at,
            chain=CHAIN,
        )


def add_requests(s: Seeder, departments: dict[str, uuid.UUID]) -> None:
    found = Requests(s, departments)
    for label, action in (
        ("payées par l'entreprise", found.company),
        ("petits achats, euros et abonnement", found.small),
        ("avances de frais et remboursement", found.advances),
        ("refus, annulation et surplus", found.decisions),
        ("partage entre pôles, budget dépassé et liens", found.shared),
        ("anciennes : expirée, prolongée, jamais justifiée", found.past),
    ):
        s.step(f"Demandes de dépense : {label}", action)
