"""Jeu de démonstration gabonais, en local uniquement (porteur, 18/11/2026 : « un compte de chaque
pour tester toutes les fonctionnalités », « peuple la base avec des infos gabonaises »).

Tout est fictif : personnes, montants, véhicules, banques. Aucun nom réel de l'entreprise.

1. Crée dans Zitadel un compte par rôle, avec le mot de passe `JINI_DEMO_PASSWORD` (second facteur
   TOTP enregistré à la première connexion ; passkey non exigée grâce à
   `JINI_LOCAL_TEST_ACCOUNTS`, local seulement).
2. Crée les comptes Jini, les fiches et les rôles (sans décision : local seulement).
3. Remplit Jini **par son API**, au nom de chaque personne (session ouverte pour l'occasion puis
   fermée) : circuits, contrôles, journal d'audit et chaînes s'appliquent comme en vrai.

Usage (pile lancée) :
  docker compose --env-file .env.example --profile demo run --build --rm demo-seed
Une seconde exécution ne recrée rien : le jeu est déjà là.
"""

import logging
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import quote

import httpx2 as httpx
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

import jini.db.models  # noqa: F401 (tous les modèles, pour les clés étrangères)
from jini.audit.journal import Category, record_event
from jini.capital.models import CapitalMovement, CapitalMovementFile
from jini.capital.service import record
from jini.config import Settings
from jini.expenses.models import Expense, ExpenseEvent, ExpenseFile, ExpensePayment
from jini.expenses.service import CHAIN as EXPENSE_CHAIN
from jini.identity.models import CapacityAssignment, FunctionAssignment, User
from jini.identity.oidc import VerifiedIdentity
from jini.identity.sessions import COOKIE_SESSION, end_session, hash_token, open_session
from jini.identity.zitadel_config import ConfigSettings, Zitadel, ZitadelConfigError
from jini.log_config import configure_logging
from jini.organisation.models import Department, PersonProfile
from jini.policies.capital import EventKind
from jini.revenues.models import Revenue
from jini.signatures.certificate import render

logger = logging.getLogger("jini.demo_seed")

DOMAIN = "jini.localhost"


@dataclass(frozen=True)
class Person:
    username: str
    given_name: str
    family_name: str
    role: str  # libellé pour la liste des comptes
    function: str | None = None
    department: str | None = None
    capacity: str | None = None


PEOPLE = (
    Person(
        "president",
        "Arnaud",
        "Mintsa Ella",
        "Président, fondateur",
        "president",
        "Direction",
        "founder",
    ),
    Person(
        "fondatrice",
        "Clarisse",
        "Ondo Mezui",
        "Directrice générale, fondatrice",
        "general_manager",
        "Direction",
        "founder",
    ),
    Person("fondateur", "Serge", "Nzoghe Bibang", "Fondateur (sans fonction)", capacity="founder"),
    Person("finance", "Rachelle", "Moussavou", "Responsable finance", "finance", "Finance"),
    Person("admin", "Kévin", "Boussougou", "Administrateur technique", "tech_admin", "Technique"),
    Person(
        "chef-pole",
        "Prisca",
        "Abogo Nzé",
        "Cheffe du pôle Opérations",
        "department_head",
        "Opérations",
    ),
    Person("rh", "Ghislain", "Mbadinga", "Ressources humaines", "hr", "Direction"),
    Person("salarie", "Yannick", "Koumba", "Salarié, pôle Opérations", "employee", "Opérations"),
    Person("commercial", "Nadège", "Mouele", "Salariée, pôle Commercial", "employee", "Commercial"),
    Person("associe", "Hortense", "Mabika", "Associée extérieure", capacity="external_shareholder"),
)
# Recettes des derniers mois terminés, du plus ancien au plus récent.
DEMO_REVENUES = (3_200_000, 4_650_000, 4_080_000, 5_960_000, 5_340_000, 7_820_000, 9_350_000)
DEPARTMENTS = ("Direction", "Finance", "Opérations", "Technique", "Commercial")


def month(back: int) -> date:
    """Premier jour du mois, `back` mois avant celui-ci : le jeu reste récent à toute date."""
    today = datetime.now(UTC).date()
    index = today.year * 12 + today.month - 1 - back
    return date(index // 12, index % 12 + 1, 1)


def recent(days: int) -> str:
    """Il y a `days` jours, sans quitter le mois en cours."""
    today = datetime.now(UTC).date()
    return max(today - timedelta(days=days), month(0)).isoformat()


def last_month(day: int) -> str:
    return month(1).replace(day=day).isoformat()


class SeedSettings(ConfigSettings):
    demo_password: SecretStr = SecretStr("")
    seed_api_url: str = "http://api:8000"


class SeedError(RuntimeError):
    pass


# --- 1. Comptes Zitadel -----------------------------------------------------------------------


def zitadel_user(zitadel: Zitadel, person: Person, password: SecretStr) -> str:
    found = zitadel.call(
        "POST",
        "/v2/users",
        {
            "queries": [
                {
                    "userNameQuery": {
                        "userName": person.username,
                        "method": "TEXT_QUERY_METHOD_EQUALS",
                    }
                }
            ]
        },
    ).get("result", [])
    if found:
        return str(found[0]["userId"])
    created = zitadel.call(
        "POST",
        "/v2/users/human",
        {
            "username": person.username,
            "profile": {"givenName": person.given_name, "familyName": person.family_name},
            "email": {"email": f"{person.username}@{DOMAIN}", "isVerified": True},
            "password": {"password": password.get_secret_value(), "changeRequired": False},
        },
    )
    return str(created["userId"])


# --- 2. Comptes, fiches et rôles dans Jini -----------------------------------------------------


def jini_people(
    db: Session, subjects: dict[str, str], departments: dict[str, uuid.UUID] | None
) -> None:
    """Comptes, fiches et qualités ; fonctions sans pôle tant que `departments` est vide, puis
    fonctions de pôle une fois les pôles créés (les attributions ne se modifient pas)."""
    start = datetime(2025, 1, 6, tzinfo=UTC)
    now = datetime.now(UTC)
    for person in PEOPLE:
        sub = subjects[person.username]
        user = db.scalar(select(User).where(User.idp_subject == sub))
        if user is None:
            user = User(idp_subject=sub, status="active", created_at=now)
            db.add(user)
            db.flush()
        if db.get(PersonProfile, user.id) is None:
            db.add(
                PersonProfile(
                    user_id=user.id,
                    given_name=person.given_name,
                    family_name=person.family_name,
                    email=f"{person.username}@{DOMAIN}",
                )
            )
        needs_department = person.department is not None and person.function != "president"
        if departments is None and needs_department:
            continue
        if person.function and not db.scalar(
            select(FunctionAssignment.id).where(FunctionAssignment.user_id == user.id)
        ):
            db.add(
                FunctionAssignment(
                    user_id=user.id,
                    function=person.function,
                    department_id=(departments or {}).get(person.department or ""),
                    started_at=start,
                    created_at=now,
                )
            )
        if person.capacity and not db.scalar(
            select(CapacityAssignment.id).where(CapacityAssignment.user_id == user.id)
        ):
            db.add(
                CapacityAssignment(
                    user_id=user.id, capacity=person.capacity, started_at=start, created_at=now
                )
            )
    db.flush()


# --- 3. Données, par l'API, au nom de chacun ----------------------------------------------------


class Api:
    """Client de l'API au nom d'une personne : session ouverte en base, cookie et jeton CSRF."""

    def __init__(self, base: str, token: str, csrf: str) -> None:
        self.http = httpx.Client(
            base_url=base,
            headers={"Cookie": f"{COOKIE_SESSION}={token}", "X-CSRF-Token": csrf},
            timeout=60,
        )

    def post(self, path: str, body: Any = None) -> Any:
        response = self.http.post(f"/api{path}", json=body)
        if response.status_code == 429:  # limite de débit de Jini : attendre, puis reprendre
            time.sleep(int(response.headers.get("Retry-After", "60")))
            response = self.http.post(f"/api{path}", json=body)
        if response.status_code >= 400:
            raise SeedError(f"POST {path} : {response.status_code} {response.text[:300]}")
        return response.json()

    def get(self, path: str) -> Any:
        response = self.http.get(f"/api{path}")
        if response.status_code >= 400:
            raise SeedError(f"GET {path} : {response.status_code}")
        return response.json()

    def pdf(self, name: str, lines: list[str]) -> str:
        """Téléverse un PDF fictif et renvoie son identifiant."""

        def send() -> httpx.Response:
            return self.http.post(
                "/api/files",
                content=render(lines),
                headers={"X-File-Name": quote(name), "Content-Type": "application/octet-stream"},
            )

        response = send()
        if response.status_code == 429:
            time.sleep(int(response.headers.get("Retry-After", "60")))
            response = send()
        if response.status_code >= 400:
            raise SeedError(f"fichier {name} : {response.status_code} {response.text[:200]}")
        return str(response.json()["id"])


class Seeder:
    def __init__(self, engine: Any, settings: Settings, base: str) -> None:
        self.engine, self.settings, self.base = engine, settings, base
        self.ids: dict[str, uuid.UUID] = {}
        self.clients: dict[str, Api] = {}
        self.sessions: list[str] = []
        self.done: list[str] = []
        self.failed: list[str] = []

    def as_(self, username: str) -> Api:
        if username not in self.clients:
            now = datetime.now(UTC)
            with Session(self.engine) as db, db.begin():
                user = db.get(User, self.ids[username])
                if user is None:
                    raise SeedError(f"compte {username} introuvable")
                identity = VerifiedIdentity(
                    sub=user.idp_subject,
                    auth_time=now,
                    amr=["user", "mfa"],
                    id_token=f"seed-{uuid.uuid4()}",
                )
                token = open_session(
                    db,
                    user=user,
                    identity=identity,
                    instant=now,
                    settings=self.settings,
                    ip=None,
                    user_agent="jini-demo-seed",
                    passkey_count=2,
                )
                db.flush()
                from jini.identity.models import UserSession

                csrf = db.scalar(
                    select(UserSession.csrf_token).where(
                        UserSession.token_hash == hash_token(token)
                    )
                )
            self.sessions.append(token)
            self.clients[username] = Api(self.base, token, str(csrf))
        return self.clients[username]

    def step(self, label: str, action: Any) -> Any:
        try:
            result = action()
        except (SeedError, httpx.HTTPError, KeyError) as exc:
            self.failed.append(f"{label} : {exc}")
            logger.warning("Étape « %s » non faite : %s", label, exc)
            return None
        self.done.append(label)
        return result

    def close(self) -> None:
        from jini.identity.models import UserSession

        now = datetime.now(UTC)
        with Session(self.engine) as db, db.begin():
            for token in self.sessions:
                row = db.scalar(
                    select(UserSession).where(UserSession.token_hash == hash_token(token))
                )
                if row is not None and row.ended_at is None:
                    end_session(row, now, "logout")
        for client in self.clients.values():
            client.http.close()


def _uid(seeder: Seeder, username: str) -> str:
    return str(seeder.ids[username])


def seed_data(s: Seeder, departments: dict[str, uuid.UUID]) -> None:
    dep = {name: str(i) for name, i in departments.items()}
    finance, president = s.as_("finance"), s.as_("president")

    # Capital : 1 000 actions de 10 000 FCFA (capital de 10 000 000 FCFA), déjà en vigueur : sans
    # actions effectives, un associé n'a aucun droit (RG-02) et la démonstration n'a pas de sens.
    def funding() -> dict[str, uuid.UUID]:
        """Un programme en trois phases, chacune ouverte par une décision qui fixe son prix."""
        view = finance.post(
            "/capital/programs",
            {
                "name": "Lancement de TaxiPay",
                "rationale": "De l'application aux premiers véhicules",
                "phases": [
                    {"name": "Phase 1 : création", "rationale": "Société, application, bureau"},
                    {"name": "Phase 2 : Libreville", "rationale": "Équiper les premiers taxis"},
                    {"name": "Phase 3 : véhicules", "rationale": "Agrandir la flotte"},
                ],
            },
        )
        [program] = view["programs"]
        opened = {}
        for key, phase, day, price in (
            ("creation", program["phases"][0], "2025-01-15", 10_000),
            ("city", program["phases"][1], "2025-09-15", 10_000),
            ("fleet", program["phases"][2], recent(5), 12_000),
        ):
            decision = president.post(
                "/decisions",
                {
                    "decided_on": day,
                    "title": f"Prix de l'action, {phase['name'].split(' :')[0].lower()}",
                    "summary": f"Prix de l'action fixé à {price:,} XAF".replace(",", " "),
                },
            )
            name = f"Levée {phase['name'].split(' :')[0].lower()}"
            rounds = finance.post(
                "/capital/rounds",
                {
                    "name": name,
                    "decision_id": decision["id"],
                    "program_id": program["id"],
                    "phase_id": phase["id"],
                    "reference_price": str(price),
                    "opened_on": day,
                    "rationale": phase["rationale"],
                },
            )["rounds"]
            opened[key] = next(uuid.UUID(r["id"]) for r in rounds if r["name"] == name)
        return opened

    def capital() -> None:
        holders = {}
        for username, kind in (
            ("president", "founder"),
            ("fondatrice", "founder"),
            ("fondateur", "founder"),
            ("associe", "external_shareholder"),
        ):
            holders[username] = finance.post(
                "/capital/shareholders", {"user_id": _uid(s, username), "kind": kind}
            )["id"]
        stages = funding()
        past_capital(s, {name: uuid.UUID(value) for name, value in holders.items()}, stages)
        # Deux mouvements récents, pour voir le circuit : l'un à valider, l'autre ouvert à
        # l'opposition des fondateurs.
        for username, shares, validated in (("associe", 50, True), ("fondateur", 20, False)):
            created = finance.post(
                "/capital/movements",
                {
                    "type": "subscription",
                    "shareholder_id": holders[username],
                    "shares": shares,
                    "funding_round_id": str(stages["fleet"]),
                    "unit_price": "12000",
                    "currency": "XAF",
                    "amount_original": str(shares * 12000),
                    "occurred_on": recent(3),
                    "rationale": "Augmentation de capital pour de nouveaux véhicules",
                },
            )
            if validated:
                president.post(f"/capital/movements/{created['id']}/validate")

    s.step("Capital : associés, actions en vigueur et mouvements récents", capital)

    categories: dict[str, str] = {}

    def expense_categories() -> None:
        for name in (
            "Carburant",
            "Entretien des véhicules",
            "Télécoms et mobile money",
            "Loyer et charges",
            "Marketing",
            "Fournitures de bureau",
            "Matériel informatique",
            "Véhicules",
        ):
            categories[name] = finance.post("/expenses/categories", {"name": name})["id"]

    s.step("Dépenses : catégories", expense_categories)

    # Le passé d'abord : les dernières dépenses affichées sont alors les plus récentes.
    def assets() -> None:
        for name, kind, amount, day, department, assignee in (
            (
                "Toyota Corolla GR-412-AB",
                "Véhicules",
                8_500_000,
                "2025-03-12",
                "Opérations",
                "salarie",
            ),
            (
                "Toyota Corolla GR-118-CD",
                "Véhicules",
                8_200_000,
                "2025-06-02",
                "Opérations",
                "chef-pole",
            ),
            (
                "Ordinateur portable Dell Latitude",
                "Matériel informatique",
                650_000,
                "2025-02-20",
                "Technique",
                "admin",
            ),
            (
                "Terminal de paiement TPE-01",
                "Matériel informatique",
                180_000,
                "2025-10-20",
                "Commercial",
                "commercial",
            ),
        ):
            # Le Président déclare : la finance, qui paie, ne peut pas payer ses propres dépenses.
            created = president.post(
                "/assets",
                {
                    "name": name,
                    "category": kind,
                    "department_id": dep[department],
                    "origin": "purchase",
                    "acquired_on": day,
                    "rationale": "Équipement de la flotte et des équipes",
                    "state": "good",
                    "assignee_id": _uid(s, assignee),
                    "expense_category_id": categories[kind],
                    "amount": str(amount),
                    "currency": "XAF",
                    "paid_by": "company",
                    "file_ids": [receipt(president, name, amount, day)],
                },
            )
            approvers = ("chef-pole", "finance") if department == "Opérations" else ("finance",)
            settle_in_the_past(
                s, uuid.UUID(created["expense_id"]), date.fromisoformat(day), approvers
            )

    if categories:
        s.step("Patrimoine : véhicules et matériel", assets)

    def running_costs() -> None:
        lead, invoice = s.as_("fondatrice"), ""
        for back, fuel, drivers in (
            (7, 420_000, 1_500_000),
            (6, 580_000, 2_350_000),
            (5, 510_000, 1_900_000),
            (4, 720_000, 3_100_000),
            (3, 650_000, 2_600_000),
            (2, 880_000, 3_800_000),
            (1, 930_000, 4_400_000),
            (0, 640_000, 2_700_000),
        ):
            day = month(back).replace(day=26) if back else date.fromisoformat(recent(8))
            # Les premiers mois partagent une facture : démonstration plus rapide.
            if back not in (6, 5, 4):
                invoice = receipt(lead, "Factures du mois", fuel + drivers, day.isoformat())
            for name, amount, what, approvers in (
                ("Carburant", fuel, "Carburant de la flotte, facture du mois", ("chef-pole",)),
                (
                    "Entretien des véhicules",
                    drivers,
                    "Location et entretien des véhicules partenaires",
                    ("chef-pole", "president"),
                ),
            ):
                past_expense(
                    s,
                    department=departments["Opérations"],
                    category=uuid.UUID(categories[name]),
                    amount=amount,
                    day=day,
                    description=what,
                    file_id=invoice,
                    approvers=approvers,
                )

    if categories:
        s.step("Dépenses : exploitation des derniers mois", running_costs)

    def expenses() -> None:
        employee, head = s.as_("salarie"), s.as_("chef-pole")
        rows = (
            (
                "Carburant",
                45000,
                last_month(3),
                "Plein Total, station de Louis",
                "Taxi GR-412-AB",
                "paid",
            ),
            (
                "Entretien des véhicules",
                85000,
                last_month(8),
                "Vidange et filtres, garage d'Owendo",
                "Révision des 10 000 km",
                "paid",
            ),
            (
                "Carburant",
                52000,
                recent(6),
                "Plein Petro Gabon, Akanda",
                "Courses de nuit",
                "paid",
            ),
            (
                "Télécoms et mobile money",
                30000,
                last_month(21),
                "Recharges Airtel des chauffeurs",
                "Forfaits data de l'application",
                "paid",
            ),
            (
                "Entretien des véhicules",
                30000,
                recent(5),
                "Réparation d'un pneu, Nzeng-Ayong",
                "Crevaison en course",
                "approved",
            ),
            (
                "Carburant",
                48500,
                recent(4),
                "Plein Oilibya, Glass",
                "Taxi GR-118-CD",
                "pending",
            ),
            (
                "Fournitures de bureau",
                12000,
                last_month(12),
                "Carnets de reçus",
                "Reçus pour les clients sans mobile money",
                "rejected",
            ),
            (
                "Carburant",
                41000,
                recent(2),
                "Plein Total, Owendo",
                "Taxi GR-412-AB",
                "pending",
            ),
        )
        for category, amount, day, description, why, outcome in rows:
            created = employee.post(
                "/expenses",
                {
                    "department_id": dep["Opérations"],
                    "category_id": categories[category],
                    "amount": str(amount),
                    "currency": "XAF",
                    "spent_on": day,
                    "description": description,
                    "rationale": why,
                    "paid_by": "employee",
                    "file_ids": [receipt(employee, description, amount, day)]
                    if day != last_month(21)
                    else [],
                },
            )
            if outcome in ("approved", "paid"):
                head.post(f"/expenses/{created['id']}/approve")
            if outcome == "paid":
                finance.post(
                    f"/expenses/{created['id']}/pay",
                    {"paid_on": day, "reference": f"AM-{day.replace('-', '')}-{amount}"},
                )
            if outcome == "rejected":
                head.post(
                    f"/expenses/{created['id']}/reject",
                    {"reason": "Déjà commandés par le pôle Finance"},
                )
        sales = s.as_("commercial")
        sales.post(
            "/expenses",
            {
                "department_id": dep["Commercial"],
                "category_id": categories["Marketing"],
                "amount": "120000",
                "currency": "XAF",
                "spent_on": recent(7),
                "description": "Impression de 2 000 flyers, Mont-Bouët",
                "rationale": "Campagne de lancement à Akanda",
                "paid_by": "company",
                "file_ids": [receipt(sales, "Impression de 2 000 flyers", 120_000, recent(7))],
            },
        )

    if categories:
        s.step("Dépenses : notes de frais", expenses)

    def budgets() -> None:
        for name, amount in (
            ("Opérations", 6_000_000),
            ("Commercial", 600_000),
            ("Technique", 400_000),
            ("Finance", 250_000),
        ):
            for back in (2, 1, 0):
                finance.post(
                    "/budgets",
                    {
                        "department_id": dep[name],
                        "month": month(back).isoformat(),
                        "amount_xaf": str(amount),
                        "rationale": "Budget mensuel voté pour le second semestre",
                    },
                )

    s.step("Budgets mensuels par pôle", budgets)

    def revenues() -> None:
        add_revenues(s, DEMO_REVENUES)
        # Le mois en cours, déjà entamé : l'accueil ne montre pas un mois à zéro.
        today = datetime.now(UTC).date()
        finance.post(
            "/revenues",
            {
                "period": today.strftime("%Y-%m"),
                "category": "sales",
                "amount": str(330_000 * today.day),
                "currency": "XAF",
                "description": "Commissions sur les courses, mois en cours",
            },
        )

    s.step("Recettes mensuelles", revenues)

    def commitments() -> None:
        for name, kind, amount, category in (
            ("Loyer du bureau d'Akanda", "rent", 450_000, "Loyer et charges"),
            ("Forfaits Airtel entreprise", "telecom", 85_000, "Télécoms et mobile money"),
            ("Hébergement de l'application", "hosting", 60_000, "Matériel informatique"),
        ):
            finance.post(
                "/commitments",
                {
                    "name": name,
                    "kind": kind,
                    "referent_id": _uid(s, "finance"),
                    "department_id": dep["Finance"],
                    "category_id": categories[category],
                    "rationale": "Contrat en cours, renouvelé chaque année",
                    "periodicity": "monthly",
                    "first_due_on": (datetime.now(UTC).date() + timedelta(days=10)).isoformat(),
                    "amount": str(amount),
                    "currency": "XAF",
                },
            )

    if categories:
        s.step("Engagements récurrents", commitments)

    def loans() -> None:
        finance.post(
            "/loans",
            {
                "lender_kind": "third_party",
                "lender_name": "Banque fictive de l'Estuaire",
                "amount": "15000000",
                "currency": "XAF",
                "granted_on": "2025-05-02",
                "maturity_on": "2028-05-02",
                "conditions": "Remboursement mensuel sur 36 mois",
                "rationale": "Achat des deux premiers véhicules",
            },
        )

    s.step("Emprunts", loans)

    def objectives() -> None:
        lead = s.as_("fondatrice")
        # Chaque étape avec son état : achevée, en cours ou à faire.
        done, going, todo = "achieved", "in_progress", "to_do"
        for title, why, priority, items in (
            (
                "50 taxis connectés à Libreville d'ici juin 2027",
                "Couvrir Libreville, Akanda et Owendo aux heures de pointe",
                "high",
                (
                    ("Recruter 30 chauffeurs", done),
                    ("Équiper chaque taxi d'un téléphone", done),
                    ("Former les chauffeurs", going),
                ),
            ),
            (
                "15 000 courses par mois",
                "Seuil de rentabilité de l'exploitation",
                "high",
                (("Campagne radio", done), ("Partenariat avec les hôtels du bord de mer", going)),
            ),
            (
                "Ouvrir Port-Gentil",
                "Deuxième ville du pays, forte demande",
                "medium",
                (("Étude de marché", todo), ("Trouver un local", todo)),
            ),
        ):
            created = lead.post(
                "/objectives",
                {
                    "title": title,
                    "rationale": why,
                    "priority": priority,
                    "owner_id": _uid(s, "fondatrice"),
                    "items": [name for name, _ in items],
                },
            )
            states = dict(items)
            if going in states.values():
                lead.post(f"/objectives/{created['id']}/status", {"status": going})
            for item in created["items"]:
                if states[item["title"]] != todo:
                    lead.post(
                        f"/objectives/items/{item['id']}/status",
                        {"status": states[item["title"]]},
                    )

    s.step("Objectifs", objectives)

    def signatures() -> None:
        """Une demande en attente, pour essayer la signature dès la première connexion."""
        finance.post(
            "/signatures",
            {
                "title": "Charte d'utilisation des véhicules",
                "message": "Merci de lire et de signer avant la fin du mois.",
                "file_id": finance.pdf(
                    "charte-vehicules.pdf",
                    [
                        "Charte d'utilisation des véhicules (exemple fictif)",
                        "",
                        "1. Le véhicule est rendu propre, avec le plein.",
                        "2. Chaque plein est déclaré dans Jini avec son reçu.",
                        "3. Tout accident est signalé le jour même.",
                    ],
                ),
                "sequential": False,
                "expires_at": (datetime.now(UTC) + timedelta(days=21)).isoformat(),
                "signers": [
                    {
                        "user_id": _uid(s, username),
                        "fields": [
                            {
                                "label": "Signature",
                                "kind": "signature",
                                "place": {
                                    "page": 1,
                                    "x": left,
                                    "y": 0.7,
                                    "width": 0.3,
                                    "height": 0.08,
                                },
                            }
                        ],
                    }
                    for username, left in (("president", 0.1), ("salarie", 0.55))
                ],
            },
        )

    s.step("Signature : une charte à signer", signatures)

    def decisions() -> None:
        president.post(
            "/decisions",
            {
                "decided_on": "2025-01-15",
                "title": "Assemblée constitutive",
                "summary": (
                    "Adoption des statuts, nomination du Président et de la Directrice générale"
                ),
                "form": "assembly",
                "grounds": "Constitution de la société, siège à Libreville",
                "participants": [
                    {"user_id": _uid(s, "fondatrice")},
                    {"user_id": _uid(s, "fondateur")},
                ],
            },
        )
        president.post(
            "/decisions",
            {
                "decided_on": last_month(1),
                "title": "Budget du semestre",
                "summary": "Budgets mensuels par pôle adoptés",
                "form": "president",
                "grounds": "Croissance des recettes depuis mai",
            },
        )

    s.step("Registre des décisions", decisions)

    def vault() -> None:
        file_id = finance.pdf(
            "statuts-exemple.pdf",
            ["Statuts (exemple fictif)", "Société par actions simplifiée", "Siège : Libreville"],
        )
        finance.post(
            "/vault",
            {
                "title": "Statuts de la société (exemple)",
                "category": "statutes",
                "roles": ["founder", "external_shareholder", "president", "general_manager"],
                "file_id": file_id,
            },
        )
        lease = finance.pdf("bail-akanda.pdf", ["Bail commercial (exemple fictif)", "Akanda"])
        finance.post(
            "/vault",
            {
                "title": "Bail du bureau d'Akanda",
                "category": "contract",
                "roles": ["president", "general_manager", "finance"],
                "file_id": lease,
                "expires_on": "2027-12-31",
            },
        )

        # Partagé avec un pôle : visible aussi dans l'onglet « Documents » de son canal (#194).
        routine = finance.pdf(
            "entretien-taxis.pdf",
            ["Entretien des taxis (exemple fictif)", "Batterie, freins et pneus chaque semaine"],
        )
        finance.post(
            "/vault",
            {
                "title": "Entretien des taxis, mode opératoire",
                "category": "other",
                "sensitive": False,
                "department_ids": [dep["Opérations"]],
                "file_id": routine,
            },
        )

    s.step("Coffre-fort : statuts et bail", vault)

    def reading() -> None:
        """#169 : une procédure ouverte aux salariés, dont le Président demande la lecture."""
        file_id = finance.pdf(
            "procedure-caisse.pdf",
            ["Procédure de caisse (exemple fictif)", "Comptage chaque soir, deux personnes"],
        )
        document = finance.post(
            "/vault",
            {
                "title": "Procédure de caisse (exemple)",
                "category": "other",
                "sensitive": False,
                "roles": ["president", "finance", "employee"],
                "file_id": file_id,
            },
        )
        president.post(
            f"/vault/{document['id']}/readings",
            {
                "kind": "procedure",
                "person_ids": [_uid(s, "salarie"), _uid(s, "commercial")],
                "due_on": (date.today() + timedelta(days=7)).isoformat(),
                "message": "À lire avant la fin de la semaine",
            },
        )

    s.step("Coffre-fort : lecture demandée", reading)

    def partners() -> None:
        """§6.I : trois partenaires fictifs à des étapes différentes."""
        head = s.as_("chef-pole")
        station = head.post(
            "/partners",
            {
                "name": "Station-service d'Owendo (exemple)",
                "contact": "Accueil de la station, 011 00 00 00",
                "reason": "Recharge et lavage des taxis la nuit, à prix négocié",
                "department_ids": [dep["Opérations"]],
                "referent_id": _uid(s, "chef-pole"),
                "status": "in_discussion",
            },
        )
        s.as_("salarie").post(
            f"/partners/{station['id']}/comments",
            {"body": "Ils ouvrent jusqu'à 23 h, c'est pratique pour l'équipe de nuit."},
        )
        head.post(
            f"/partners/{station['id']}/status",
            {"status": "to_sign", "reason": "Tarif accepté, contrat en préparation"},
        )
        president.post(
            "/partners",
            {
                "name": "Opérateur de paiement mobile (exemple)",
                "reason": "Encaisser les courses par mobile money",
                "department_ids": [dep["Commercial"], dep["Finance"]],
                "referent_id": _uid(s, "president"),
            },
        )
        ended = president.post(
            "/partners",
            {
                "name": "Agence de publicité (exemple)",
                "reason": "Campagne de lancement à Libreville",
                "department_ids": [dep["Commercial"]],
                "referent_id": _uid(s, "president"),
                "status": "in_discussion",
            },
        )
        president.post(
            f"/partners/{ended['id']}/status",
            {"status": "ended", "reason": "Budget reporté à l'an prochain"},
        )

    s.step("Partenaires", partners)

    def signature() -> None:
        file_id = finance.pdf(
            "contrat-chauffeur.pdf",
            [
                "Contrat de partenariat chauffeur (exemple fictif)",
                "",
                "Entre la société et le chauffeur partenaire.",
                "Fait à Libreville.",
            ],
        )
        finance.post(
            "/signatures",
            {
                "title": "Contrat de partenariat chauffeur",
                "message": "Merci de relire puis signer avant la fin du mois.",
                "file_id": file_id,
                "sequential": True,
                "expires_at": (datetime.now(UTC) + timedelta(days=21)).isoformat(),
                "signers": [
                    {
                        "user_id": _uid(s, "fondatrice"),
                        "fields": [
                            _field("Signature", "signature", 0.1, 0.72, 0.3, 0.085),
                            _field("Date", "signing_date", 0.1, 0.82),
                        ],
                    },
                    {
                        "email": "chauffeur.exemple@example.ga",
                        "name": "Jean-Paul Ndong (fictif)",
                        "fields": [
                            _field("Signature", "signature", 0.55, 0.72, 0.3, 0.085),
                            _field("Nom et prénom", "full_name", 0.55, 0.82),
                            _field("Téléphone", "phone", 0.55, 0.86),
                            _field("Adresse", "address", 0.55, 0.9),
                        ],
                    },
                ],
                "sender_fields": [
                    _field("Commission par course", "amount", 0.1, 0.4, 0.6) | {"value": "500"}
                ],
            },
        )

    s.step("Signature : contrat à signer", signature)

    def payroll() -> None:
        for username, job, department, salary, hired in (
            ("chef-pole", "Cheffe du pôle Opérations", "Opérations", 650_000, "2025-03-03"),
            ("finance", "Responsable finance", "Finance", 700_000, "2025-02-03"),
            ("salarie", "Coordinateur des chauffeurs", "Opérations", 350_000, "2025-06-02"),
            ("commercial", "Chargée de clientèle", "Commercial", 320_000, "2025-09-01"),
        ):
            finance.post(
                "/payroll/contracts",
                {
                    "user_id": _uid(s, username),
                    "job_title": job,
                    "department_id": dep[department],
                    "contract_type": "permanent",
                    "hired_on": hired,
                    "base_salary_xaf": str(salary),
                    "rationale": "Embauche (exemple fictif)",
                },
            )
        for username, kind, quantity, why in (
            ("salarie", "bonus", 25_000, "Prime de ponctualité de l'équipe"),
            ("salarie", "overtime", 6, "Courses de nuit du week-end"),
            ("commercial", "leave", 2, "Congés posés"),
        ):
            finance.post(
                "/payroll/items",
                {
                    "user_id": _uid(s, username),
                    "period": month(0).strftime("%Y-%m"),
                    "kind": kind,
                    "quantity": str(quantity),
                    "rationale": why,
                },
            )

        for username in ("salarie", "commercial", "chef-pole", "finance"):
            finance.post(
                "/payroll/payslips",
                {
                    "user_id": _uid(s, username),
                    "period": month(1).strftime("%Y-%m"),
                    "file_id": finance.pdf(
                        f"fiche-{username}.pdf",
                        ["Fiche de paie (exemple fictif)", f"Période : {month(1):%m/%Y}", username],
                    ),
                },
            )

    s.step("Paie : contrats, éléments du mois et fiches", payroll)

    def minutes() -> None:
        decision = next(
            d
            for d in president.get("/decisions")["decisions"]
            if d["title"] == "Assemblée constitutive"
        )
        president.post("/templates/proces_verbal/from-register", {"source_id": decision["id"]})

    s.step("Modèles : procès-verbal de l'assemblée", minutes)

    def messages() -> None:
        def say(who: str, conversation: str, body: str, **more: Any) -> str:
            sent = s.as_(who).post(
                f"/messaging/conversations/{conversation}/messages", {"body": body, **more}
            )
            return str(sent["id"])

        overview = president.get("/messaging")
        company = next(t["id"] for t in overview["teams"] if t["kind"] == "company")
        general = next(
            c["id"] for c in overview["conversations"] if c["team_id"] == company and c["general"]
        )
        news = say(
            "president",
            general,
            "**Bonjour à tous.** La messagerie est ouverte : ici, les nouvelles de l'entreprise ; "
            "les questions d'argent restent dans les pages Dépenses et Capital.",
        )
        president.post(f"/messaging/messages/{news}/pin", {"pinned": True})
        for who in ("salarie", "finance", "chef-pole"):
            s.as_(who).post(
                f"/messaging/messages/{news}/reaction", {"reaction": "like", "active": True}
            )

        operations = next(
            c["id"]
            for c in s.as_("chef-pole").get("/messaging")["conversations"]
            if c["kind"] == "channel" and c["team_id"] != company
        )
        say(
            "chef-pole",
            operations,
            "Planning de demain :\n- 6 h : contrôle des batteries\n- 7 h : sortie des taxis\n"
            "- 18 h : recharge à Akanda",
        )
        say(
            "salarie",
            operations,
            f"Bien reçu @{{{_uid(s, 'chef-pole')}}}, je prends les batteries.",
        )

        direct = s.as_("salarie").post("/messaging/direct", {"person_id": _uid(s, "finance")})["id"]
        asked = say("salarie", direct, "Bonjour, avez-vous reçu mon reçu de carburant ?")
        say("finance", direct, "Oui, il est validé. Paiement vendredi.", reply_to=asked)

        group = s.as_("commercial").post(
            "/messaging/groups",
            {
                "name": "Station d'Owendo",
                "people": [_uid(s, who) for who in ("chef-pole", "president", "associe")],
            },
        )["id"]
        say("commercial", group, "Le garage d'Owendo propose une visite jeudi à 10 h.")
        say("associe", group, "Je peux venir jeudi.")

        # Étape F0 (#207) : un groupe sans nom, né d'une conversation à deux, avec son historique.
        unnamed = s.as_("salarie").post(
            f"/messaging/conversations/{direct}/extend",
            {"people": [_uid(s, "chef-pole")], "share_history": True},
        )["id"]
        say("salarie", unnamed, "Je vous ajoute : le reçu concerne le véhicule du pôle.")

        # Étape B (#192) : une carte, un message important, un statut, un message gardé.
        expense = s.as_("salarie").get("/expenses")["expenses"][0]
        say(
            "salarie",
            operations,
            "Voici la dépense dont nous parlions.",
            card={"kind": "expense", "id": expense["id"]},
        )
        safety = say(
            "chef-pole",
            operations,
            "Contrôle de sécurité vendredi à 8 h : tout le monde est attendu au dépôt.",
            priority="important",
        )
        s.as_("salarie").post(f"/messaging/messages/{safety}/save", {"saved": True})
        s.as_("finance").post(
            "/messaging/status",
            {
                "text": "En déplacement à Port-Gentil",
                "until": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
            },
        )

        # Étape C (#193) : des réponses qui citent (ADR-0060), un sondage.
        for who, body in (
            ("salarie", "Faut-il apporter les carnets d'entretien ?"),
            ("chef-pole", "Oui, ceux des trois derniers mois."),
        ):
            say(who, operations, body, reply_to=safety)
        poll = s.as_("chef-pole").post(
            f"/messaging/conversations/{operations}/polls",
            {
                "question": "Quel jour pour le repas d'équipe ?",
                "options": ["Jeudi midi", "Vendredi midi", "Vendredi soir"],
            },
        )
        s.as_("salarie").post(
            f"/messaging/messages/{poll['id']}/vote",
            {"option_id": poll["poll"]["options"][1]["id"]},
        )

        # Un envoi prévu et un rappel, dans « À venir » (#195).
        tomorrow = (datetime.now(UTC) + timedelta(days=1)).isoformat()
        s.as_("chef-pole").post(
            f"/messaging/conversations/{operations}/scheduled",
            {"body": "Pensez aux justificatifs avant vendredi.", "send_at": tomorrow},
        )
        s.as_("salarie").post(f"/messaging/messages/{poll['id']}/remind", {"remind_at": tomorrow})

        # Étape F2 (#209) : une équipe commune à deux propriétaires, une associée extérieure
        # invitée, un canal privé ; les mentions de tous nourrissent l'activité (#210).
        launch = s.as_("chef-pole").post(
            "/messaging/teams",
            {
                "name": "Lancement Libreville",
                "color": "amber",
                "people": [_uid(s, who) for who in ("commercial", "salarie", "president")],
            },
        )["id"]
        overview = s.as_("chef-pole").get("/messaging")
        room = next(c for c in overview["conversations"] if c["id"] == launch)
        team = f"/messaging/teams/{room['team_id']}"
        s.as_("chef-pole").post(
            f"{team}/owners", {"person_id": _uid(s, "commercial"), "owner": True}
        )
        s.as_("chef-pole").post(f"{team}/members", {"person_id": _uid(s, "associe")})
        opening = say(
            "chef-pole", launch, "@{team} Ouverture le 15 : 20 véhicules, dépôt d'Owendo."
        )
        say("commercial", launch, "La radio confirme trois passages.", reply_to=opening)
        say("associe", launch, "Merci, je relaie autour de moi.", reply_to=opening)
        hiring = s.as_("chef-pole").post(
            f"{team}/channels",
            {"name": "Recrutement", "private": True, "people": [_uid(s, "commercial")]},
        )["id"]
        say("chef-pole", hiring, "Deux entretiens de chauffeurs jeudi matin.")

    s.step("Messagerie : canaux, conversation privée et groupe", messages)


def receipt(api: Api, what: str, amount: int, day: str) -> str:
    """Justificatif fictif : sans lui, chacun verrait des rappels partout."""
    lines = ["Reçu (exemple fictif)", what, f"{amount} FCFA", f"Le {day}", str(uuid.uuid4())]
    return api.pdf(f"recu-{day}.pdf", lines)


def _field(
    label: str, kind: str, x: float, y: float, width: float = 0.3, height: float = 0.028
) -> dict[str, Any]:
    """Champ de signature, posé sur la première page."""
    place = {"page": 1, "x": x, "y": y, "width": width, "height": height}
    return {"label": label, "kind": kind, "place": place}


def add_revenues(s: Seeder, history: tuple[int, ...]) -> None:
    """Recettes mensuelles : par l'API pour un mois ouvert ; un mois déjà clôturé (règle de Jini :
    seule une correction y entre) reçoit l'historique de démonstration directement en base."""
    description = "Commissions sur les courses (Airtel Money et Moov Money)"
    finance = s.as_("finance")
    for back, amount in zip(range(len(history), 0, -1), history, strict=True):
        period = month(back)
        try:
            finance.post(
                "/revenues",
                {
                    "period": period.strftime("%Y-%m"),
                    "category": "sales",
                    "amount": str(amount),
                    "currency": "XAF",
                    "description": description,
                },
            )
        except SeedError as exc:
            if "month_closed" not in str(exc):
                raise
            with Session(s.engine) as db, db.begin():
                db.add(
                    Revenue(
                        period=period,
                        category="sales",
                        amount_original=Decimal(amount),
                        currency="XAF",
                        amount_xaf=Decimal(amount),
                        description=description,
                        recorded_by=s.ids["finance"],
                        recorded_at=datetime.now(UTC),
                    )
                )


def past_capital(s: Seeder, holders: dict[str, uuid.UUID], stages: dict[str, uuid.UUID]) -> None:
    """Capital constitué en deux phases, proposé, validé et devenu effectif il y a longtemps.
    L'API ne remonte pas le temps : les mêmes écritures (événements et journal chaîné) sont faites
    ici, aux dates passées. L'associé extérieur n'a pas encore tout versé."""
    proposer, validator = s.ids["finance"], s.ids["president"]
    finance = s.as_("finance")
    founding = date(2025, 1, 15)
    # Une seule attestation de la banque pour les fondateurs, un avis de virement par la suite.
    proofs = {
        "creation": receipt(finance, "Attestation de dépôt du capital", 6_500_000, "2025-01-15"),
        "city": receipt(finance, "Avis de virement", 2_000_000, "2025-09-30"),
        "associe": receipt(finance, "Avis de virement", 1_000_000, "2025-09-30"),
    }
    with Session(s.engine) as db, db.begin():
        for username, stage, shares, day, paid in (
            ("fondatrice", "creation", 250, founding, 250),
            ("fondateur", "creation", 200, founding, 200),
            ("president", "creation", 200, founding, 200),
            ("fondatrice", "city", 100, date(2025, 9, 30), 100),
            ("fondateur", "city", 50, date(2025, 9, 30), 50),
            ("president", "city", 50, date(2025, 9, 30), 50),
            ("associe", "city", 150, date(2025, 9, 30), 100),
        ):
            at = datetime(day.year, day.month, day.day, 9, tzinfo=UTC)
            # Personne ne valide sa propre ligne : celle du Président est validée par la finance,
            # sur proposition de la Directrice générale.
            by, checker = (
                (s.ids["fondatrice"], proposer)
                if username == "president"
                else (proposer, validator)
            )
            subscription = None
            for kind, count, amount, why in (
                ("subscription", shares, shares, "Engagement pris en assemblée"),
                ("capital_payment", 0, paid, "Virement sur le compte de la société"),
            ):
                row = CapitalMovement(
                    type=kind,
                    shareholder_id=holders[username],
                    subscription_id=subscription,
                    funding_round_id=stages[stage] if count else None,
                    shares=count,
                    unit_price=Decimal(10000) if count else None,
                    currency="XAF",
                    amount_original=Decimal(amount * 10000),
                    amount_xaf=Decimal(amount * 10000),
                    due_date=month(-6) if count and paid < shares else None,
                    occurred_on=day,
                    rationale=why,
                    proposed_by=by,
                    proposed_at=at,
                )
                db.add(row)
                db.flush()
                subscription = subscription or row.id
                if not count:
                    proof = proofs.get(username, proofs[stage])
                    db.add(CapitalMovementFile(movement_id=row.id, file_id=uuid.UUID(proof)))
                record(db, row, EventKind.VALIDATED, actor=checker, at=at + timedelta(hours=2))
                record(db, row, EventKind.EFFECTIVE, actor=None, at=at + timedelta(days=8))
                db.flush()


def past_expense(
    s: Seeder,
    *,
    department: uuid.UUID,
    category: uuid.UUID,
    amount: int,
    day: date,
    description: str,
    file_id: str,
    approvers: tuple[str, ...],
) -> None:
    """Dépense d'un mois déjà clôturé. Passée par l'API aujourd'hui, elle compterait dans le mois
    encore ouvert (règle de Jini) : les mêmes lignes sont donc écrites ici, à leur date."""
    with Session(s.engine) as db, db.begin():
        row = Expense(
            department_id=department,
            category_id=category,
            amount_original=Decimal(amount),
            currency="XAF",
            amount_xaf=Decimal(amount),
            spent_on=day,
            description=description,
            rationale="Dépense courante de l'exploitation",
            paid_by="company",
            author_id=s.ids["fondatrice"],
            submitted_at=datetime(day.year, day.month, day.day, 8, tzinfo=UTC),
        )
        db.add(row)
        db.flush()
        db.add(ExpenseFile(expense_id=row.id, file_id=uuid.UUID(file_id)))
        expense_id = row.id
    settle_in_the_past(s, expense_id, day, approvers)


def settle_in_the_past(
    s: Seeder, expense_id: uuid.UUID, day: date, approvers: tuple[str, ...]
) -> None:
    """Validations puis paiement par la finance, à la date de la dépense."""
    at = datetime(day.year, day.month, day.day, 10, tzinfo=UTC)
    with Session(s.engine) as db, db.begin():

        def trace(kind: str, actor: uuid.UUID, when: datetime) -> None:
            record_event(
                db,
                category=Category.BUSINESS,
                action=f"expense.{kind}",
                actor_id=actor,
                resource_type="expense",
                resource_id=expense_id,
                occurred_at=when,
                chain=EXPENSE_CHAIN,
            )

        for hours, username in enumerate(approvers):
            when = at + timedelta(hours=hours)
            db.add(
                ExpenseEvent(
                    expense_id=expense_id,
                    kind="approved",
                    actor_id=s.ids[username],
                    occurred_at=when,
                )
            )
            trace("approved", s.ids[username], when)
        when = at + timedelta(hours=5)
        db.add(
            ExpensePayment(
                expense_id=expense_id,
                kind="paid",
                paid_on=day,
                reference=f"VIR-{day:%Y%m%d}",
                actor_id=s.ids["finance"],
                occurred_at=when,
            )
        )
        trace("paid", s.ids["finance"], when)


def missing_requests(s: Seeder) -> bool:
    """Demandes de dépense (#249), aussi sur une démonstration remplie avant elles."""
    from jini.demo.requests import add_requests
    from jini.expense_requests.models import ExpenseRequest

    with Session(s.engine) as db:
        if db.scalar(select(ExpenseRequest.id).limit(1)) is not None:
            return False
        departments = {d.name: d.id for d in db.scalars(select(Department))}
    add_requests(s, departments)
    return True


def already_seeded(db: Session) -> bool:
    return db.scalar(select(Department.id).where(Department.name == "Opérations")) is not None


def seed(
    subjects: dict[str, str], app_settings: Settings, base: str, only_revenues: bool = False
) -> Seeder:
    """Remplit Jini pour ces comptes ; le résultat dit ce qui est fait et ce qui ne l'est pas."""
    engine = create_engine(app_settings.app_database_url(), hide_parameters=True)
    seeder = Seeder(engine, app_settings, base)
    try:
        with Session(engine) as db, db.begin():
            fresh = not already_seeded(db)
            # Les pôles se créent par l'API, mais les rôles des chefs en dépendent : le Président
            # d'abord, puis les pôles, puis les autres rôles.
            jini_people(db, subjects, None)
        for p in PEOPLE:
            with Session(engine) as db:
                found = db.scalar(select(User.id).where(User.idp_subject == subjects[p.username]))
                if found is None:
                    raise SeedError(f"compte {p.username} introuvable")
                seeder.ids[p.username] = found
        departments: dict[str, uuid.UUID] = {}
        if fresh:
            president = seeder.as_("president")
            existing = {
                d["name"]: uuid.UUID(d["id"])
                for d in president.get("/departments")["departments"]
                if d["active"]
            }
            for name in DEPARTMENTS:
                departments[name] = existing.get(name) or uuid.UUID(
                    president.post("/departments", {"name": name, "rationale": "Organisation"})[
                        "id"
                    ]
                )
            with Session(engine) as db, db.begin():
                # Fonctions rattachées à un pôle, maintenant qu'ils existent.
                jini_people(db, subjects, departments)
            seed_data(seeder, departments)
            missing_requests(seeder)
        elif only_revenues:
            seeder.step("Recettes mensuelles", lambda: add_revenues(seeder, DEMO_REVENUES))
        elif not missing_requests(seeder):
            logger.info("Jeu de démonstration déjà présent : comptes vérifiés, rien d'autre")
    finally:
        seeder.close()
        engine.dispose()
    return seeder


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    settings = SeedSettings()
    if settings.environment != "local":
        logger.error("Jeu de démonstration refusé hors du local")
        return 1
    if not settings.demo_password.get_secret_value():
        logger.error("JINI_DEMO_PASSWORD manquant")
        return 1
    zitadel = Zitadel(settings)
    try:
        subjects = {p.username: zitadel_user(zitadel, p, settings.demo_password) for p in PEOPLE}
    except ZitadelConfigError as exc:
        logger.error("Comptes Zitadel impossibles : %s", exc)
        return 1
    finally:
        zitadel.close()
    seeder = seed(
        subjects,
        Settings(),
        settings.seed_api_url,
        only_revenues="--revenues" in (sys.argv[1:] if argv is None else argv),
    )
    print("\nComptes de test (mot de passe : celui de JINI_DEMO_PASSWORD) :")
    for p in PEOPLE:
        print(f"  {p.username:<12} {p.given_name} {p.family_name} : {p.role}")
    print(f"\nÉtapes faites : {len(seeder.done)} ; non faites : {len(seeder.failed)}")
    for line in seeder.failed:
        print(f"  - {line}")
    return 1 if seeder.failed else 0


if __name__ == "__main__":
    sys.exit(main())
