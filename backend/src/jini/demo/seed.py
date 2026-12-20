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
from jini.config import Settings
from jini.identity.models import CapacityAssignment, FunctionAssignment, User
from jini.identity.oidc import VerifiedIdentity
from jini.identity.sessions import COOKIE_SESSION, end_session, hash_token, open_session
from jini.identity.zitadel_config import ConfigSettings, Zitadel, ZitadelConfigError
from jini.log_config import configure_logging
from jini.organisation.models import Department, PersonProfile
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
DEMO_REVENUES = (3_200_000, 4_150_000, 5_080_000, 5_960_000, 7_240_000, 8_120_000, 9_350_000)
DEPARTMENTS = ("Direction", "Finance", "Opérations", "Technique", "Commercial")


def month(back: int) -> date:
    """Premier jour du mois, `back` mois avant celui-ci : le jeu reste récent à toute date."""
    today = datetime.now(UTC).date()
    index = today.year * 12 + today.month - 1 - back
    return date(index // 12, index % 12 + 1, 1)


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
        if response.status_code >= 400:
            raise SeedError(f"POST {path} : {response.status_code} {response.text[:300]}")
        return response.json()

    def get(self, path: str) -> Any:
        response = self.http.get(f"/api{path}")
        if response.status_code >= 400:
            raise SeedError(f"GET {path} : {response.status_code}")
        return response.json()

    def pdf(self, name: str, lines: list[str]) -> str:
        """Téléverse un PDF fictif et renvoie son identifiant."""
        response = self.http.post(
            "/api/files",
            content=render(lines),
            headers={"X-File-Name": quote(name), "Content-Type": "application/octet-stream"},
        )
        if response.status_code >= 400:
            raise SeedError(f"fichier {name} : {response.status_code} {response.text[:200]}")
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
            self.failed.append(f"{label} : {exc}")
            logger.warning("Étape « %s » non faite : %s", label, exc)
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

    # Capital : 1 000 actions de 10 000 FCFA (capital de 10 000 000 FCFA).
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
        for username, shares, day in (
            ("fondatrice", 350, "2025-01-15"),
            ("fondateur", 250, "2025-01-15"),
            ("associe", 150, "2025-09-30"),
            ("president", 250, "2025-01-15"),
        ):
            created = finance.post(
                "/capital/movements",
                {
                    "type": "subscription",
                    "shareholder_id": holders[username],
                    "shares": shares,
                    "unit_price": "10000",
                    "currency": "XAF",
                    "amount_original": str(shares * 10000),
                    "occurred_on": day,
                    "rationale": "Souscription au capital de constitution (statuts, Libreville)",
                },
            )
            # Le Président ne valide pas son propre mouvement : il reste en attente (circuit).
            if username != "president":
                president.post(f"/capital/movements/{created['id']}/validate")

    s.step("Capital : actionnaires et souscriptions", capital)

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

    s.step("Dépenses : catégories", expense_categories)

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
                last_month(17),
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
                last_month(4),
                "Réparation d'un pneu, Nzeng-Ayong",
                "Crevaison en course",
                "approved",
            ),
            (
                "Carburant",
                48500,
                last_month(10),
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
                last_month(15),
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
                "spent_on": last_month(6),
                "description": "Impression de 2 000 flyers, Mont-Bouët",
                "rationale": "Campagne de lancement à Akanda",
                "paid_by": "company",
            },
        )

    if categories:
        s.step("Dépenses : notes de frais", expenses)

    def budgets() -> None:
        for name, amount in (
            ("Opérations", 1_500_000),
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

    s.step("Recettes mensuelles", revenues)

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
                "2026-04-15",
                "Commercial",
                "commercial",
            ),
        ):
            finance.post(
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
                },
            )

    if categories:
        s.step("Patrimoine : véhicules et matériel", assets)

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
        for title, why, priority, items in (
            (
                "50 taxis connectés à Libreville d'ici juin 2027",
                "Couvrir Libreville, Akanda et Owendo aux heures de pointe",
                "high",
                [
                    "Recruter 30 chauffeurs",
                    "Équiper chaque taxi d'un téléphone",
                    "Former les chauffeurs",
                ],
            ),
            (
                "15 000 courses par mois",
                "Seuil de rentabilité de l'exploitation",
                "high",
                ["Campagne radio", "Partenariat avec les hôtels du bord de mer"],
            ),
            (
                "Ouvrir Port-Gentil",
                "Deuxième ville du pays, forte demande",
                "medium",
                ["Étude de marché", "Trouver un local"],
            ),
        ):
            lead.post(
                "/objectives",
                {
                    "title": title,
                    "rationale": why,
                    "priority": priority,
                    "owner_id": _uid(s, "fondatrice"),
                    "items": items,
                },
            )

    s.step("Objectifs", objectives)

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
            ["Statuts (exemple fictif)", "Société par actions simplifiée", "Siège : Libreville"],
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

    s.step("Coffre-fort : statuts et bail", vault)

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

    s.step("Signature : contrat à signer", signature)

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

    s.step("Paie : contrats et éléments du mois", payroll)

    def minutes() -> None:
        decision = next(
            d
            for d in president.get("/decisions")["decisions"]
            if d["title"] == "Assemblée constitutive"
        )
        president.post("/templates/proces_verbal/from-register", {"source_id": decision["id"]})

    s.step("Modèles : procès-verbal de l'assemblée", minutes)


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


def already_seeded(db: Session) -> bool:
    return db.scalar(select(Department.id).where(Department.name == "Opérations")) is not None


def seed(
    subjects: dict[str, str], app_settings: Settings, base: str, only_revenues: bool = False
) -> Seeder:
    """Remplit Jini pour ces comptes ; le résultat dit ce qui est fait et ce qui ne l'est pas."""
    engine = create_engine(app_settings.app_database_url())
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
        elif only_revenues:
            seeder.step("Recettes mensuelles", lambda: add_revenues(seeder, DEMO_REVENUES))
        else:
            logger.info("Jeu de démonstration déjà présent : comptes vérifiés, rien d'autre")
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
        logger.error("Comptes Zitadel impossibles : %s", exc)
        return 1
    finally:
        zitadel.close()
    seeder = seed(
        subjects,
        Settings(),
        settings.seed_api_url,
        only_revenues="--revenues" in (sys.argv[1:] if argv is None else argv),
    )
    print("\nComptes de test (mot de passe : celui de JINI_DEMO_PASSWORD) :")
    for p in PEOPLE:
        print(f"  {p.username:<12} {p.given_name} {p.family_name} : {p.role}")
    print(f"\nÉtapes faites : {len(seeder.done)} ; non faites : {len(seeder.failed)}")
    for line in seeder.failed:
        print(f"  - {line}")
    return 1 if seeder.failed else 0


if __name__ == "__main__":
    sys.exit(main())
