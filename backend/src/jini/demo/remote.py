"""Démonstration sur Render : dix comptes fictifs et, sur option, le jeu complet du local.

1. Comptes (ADR-0050) : vrais comptes Zitadel, créés par le compte de service de l'API (ADR-0020)
   avec le mot de passe `JINI_DEMO_PASSWORD` ; Zitadel impose le second facteur à la première
   connexion, Jini une passkey pour les rôles sensibles. Comptes Jini, fiches, pôles, fonctions et
   qualités en une transaction : une relance ne crée rien deux fois ; chaque création est tracée
   sans acteur humain, puis l'import par l'événement `demo.fixture.imported`.
2. Jeu complet (`JINI_DEMO_DATA=true`, ADR-0051, choix du porteur du 21/12/2026) : le jeu local
   (`jini.demo.seed.seed`) remplit Jini par l'API qui vient de démarrer, au nom des personnes
   fictives, avec des sessions ouvertes et fermées aussitôt. Aucune route ne l'expose ; il ne
   tourne qu'au démarrage du service, une seule fois (il s'arrête si ses pôles existent déjà).

Garde-fous, avant tout appel : refus en production, refus sans `JINI_DEMO_ACCOUNTS=true`, refus
si le nom de la base ne contient pas « demo », refus d'un mot de passe de moins de 12 caractères.
Le garde-fou « local seulement » de `python -m jini.demo.seed` reste inchangé.

Usage : lancé par `start-render.sh`, en arrière-plan de l'API : `python -m jini.demo.remote`.
"""

import logging
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx2 as httpx
from pydantic import SecretStr
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

import jini.db.models  # noqa: F401 (tous les modèles, pour les clés étrangères)
from jini.audit.journal import Category, record_event
from jini.config import Settings
from jini.demo import seed
from jini.demo.people import DEPARTMENTS, PEOPLE, Person
from jini.identity.models import CapacityAssignment, FunctionAssignment, User
from jini.identity.zitadel_config import ConfigSettings, Zitadel, ZitadelConfigError
from jini.log_config import configure_logging
from jini.organisation.models import Department, PersonProfile
from jini.organisation.routes import slug, unique_code

logger = logging.getLogger("jini.demo_remote")

FIXTURE_SET = "render-demo-accounts"
FIXTURE_VERSION = "1"
# Domaine réservé (RFC 2606) : aucun mail de la démo n'arrive chez une vraie personne.
EMAIL_DOMAIN = "demo.example.com"
RATIONALE = "Démo Render : comptes de démonstration fictifs (ADR-0050)"
STARTED_AT = datetime(2025, 1, 6, tzinfo=UTC)
MIN_PASSWORD = 12


class DemoSettings(Settings):
    demo_accounts: bool = False
    demo_password: SecretStr = SecretStr("")
    # Jeu complet du local (ADR-0051) : actions faites au nom des personnes fictives.
    demo_data: bool = False
    demo_api_url: str = "http://127.0.0.1:8000"


class DemoRefusedError(RuntimeError):
    """Un garde-fou refuse l'import."""


@dataclass(frozen=True)
class Outcome:
    accounts_created: int
    accounts_reused: int
    assignments_created: int


def email(person: Person) -> str:
    return f"{person.username}@{EMAIL_DOMAIN}"


def check(settings: DemoSettings) -> None:
    """Garde-fous, avant tout appel à Zitadel ou à la base."""
    if settings.environment == "production":
        raise DemoRefusedError("refusé en production")
    if not settings.demo_accounts:
        raise DemoRefusedError("JINI_DEMO_ACCOUNTS n'est pas activé")
    if "demo" not in settings.db_name.lower():
        raise DemoRefusedError("la base ne porte pas « demo » dans son nom")
    if len(settings.demo_password.get_secret_value()) < MIN_PASSWORD:
        raise DemoRefusedError(
            f"JINI_DEMO_PASSWORD absent ou de moins de {MIN_PASSWORD} caractères"
        )


class DemoIdentities:
    """Comptes Zitadel de la démo, par le compte de service de l'API (ADR-0020)."""

    def __init__(self, settings: Settings) -> None:
        if settings.zitadel_service_token_file is None:
            raise DemoRefusedError("JINI_ZITADEL_SERVICE_TOKEN_FILE manquant (ADR-0020)")
        self._zitadel = Zitadel(
            ConfigSettings(
                environment=settings.environment,
                zitadel_api_url=settings.zitadel_api_url,
                auth_host=urlsplit(settings.oidc_issuer).hostname or "",
                zitadel_pat_file=settings.zitadel_service_token_file,
            )
        )

    def close(self) -> None:
        self._zitadel.close()

    def ensure(self, person: Person, password: SecretStr) -> str:
        query = {"userName": person.username, "method": "TEXT_QUERY_METHOD_EQUALS"}
        found = self._zitadel.call(
            "POST", "/v2/users", {"queries": [{"userNameQuery": query}]}
        ).get("result", [])
        if found:
            return str(found[0]["userId"])
        created = self._zitadel.call(
            "POST",
            "/v2/users/human",
            {
                "username": person.username,
                "profile": {"givenName": person.given_name, "familyName": person.family_name},
                "email": {"email": email(person), "isVerified": True},
                "password": {"password": password.get_secret_value(), "changeRequired": False},
            },
        )
        return str(created["userId"])


def _event(
    db: Session,
    action: str,
    resource_type: str,
    resource_id: uuid.UUID | None,
    after: dict[str, Any],
) -> None:
    record_event(
        db,
        category=Category.BUSINESS,
        action=action,
        actor_id=None,
        resource_type=resource_type,
        resource_id=resource_id,
        occurred_at=datetime.now(UTC),
        after=after,
        rationale=RATIONALE,
    )


def _departments(db: Session, instant: datetime) -> dict[str, uuid.UUID]:
    ids: dict[str, uuid.UUID] = {}
    for name in DEPARTMENTS:
        existing = db.scalar(
            select(Department.id).where(
                Department.active, func.lower(Department.name) == name.lower()
            )
        )
        if existing is not None:
            ids[name] = existing
            continue
        department = Department(
            code=unique_code(db, name),
            name=name,
            active=True,
            created_at=instant,
            updated_at=instant,
        )
        db.add(department)
        db.flush()
        _event(
            db,
            "department.created",
            "department",
            department.id,
            {"code": department.code, "name": slug(name), "active": True},
        )
        ids[name] = department.id
    return ids


def import_accounts(db: Session, subjects: dict[str, str], instant: datetime) -> Outcome:
    """Comptes, fiches, pôles, fonctions et qualités ; ce qui existe déjà est laissé tel quel."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('jini.demo.remote', 0))"))
    departments = _departments(db, instant)
    created = reused = assignments = 0
    for person in PEOPLE:
        subject = subjects[person.username]
        user = db.scalar(select(User).where(User.idp_subject == subject))
        if user is None:
            user = User(idp_subject=subject, status="active", created_at=instant)
            db.add(user)
            db.flush()
            created += 1
        else:
            reused += 1
        if db.get(PersonProfile, user.id) is None:
            db.add(
                PersonProfile(
                    user_id=user.id,
                    given_name=person.given_name,
                    family_name=person.family_name,
                    email=email(person),
                    created_at=instant,
                    updated_at=instant,
                )
            )
        if person.function and not db.scalar(
            select(FunctionAssignment.id).where(FunctionAssignment.user_id == user.id)
        ):
            department = None
            if person.department and person.function != "president":
                department = departments[person.department]
            function = FunctionAssignment(
                user_id=user.id,
                function=person.function,
                department_id=department,
                started_at=STARTED_AT,
                created_at=instant,
            )
            db.add(function)
            db.flush()
            _event(
                db,
                "function_assignment.created",
                "function_assignment",
                function.id,
                {"user_id": user.id, "function": person.function, "department_id": department},
            )
            assignments += 1
        if person.capacity and not db.scalar(
            select(CapacityAssignment.id).where(CapacityAssignment.user_id == user.id)
        ):
            capacity = CapacityAssignment(
                user_id=user.id, capacity=person.capacity, started_at=STARTED_AT, created_at=instant
            )
            db.add(capacity)
            db.flush()
            _event(
                db,
                "capacity_assignment.created",
                "capacity_assignment",
                capacity.id,
                {"user_id": user.id, "capacity": person.capacity},
            )
            assignments += 1
    if created or assignments:
        _event(
            db,
            "demo.fixture.imported",
            "demo_fixture",
            None,
            {"set": FIXTURE_SET, "version": FIXTURE_VERSION, "accounts": created},
        )
    return Outcome(created, reused, assignments)


def _wait_for_api(base: str, attempts: int = 60) -> bool:
    for _ in range(attempts):
        try:
            if httpx.get(f"{base}/api/health", timeout=5).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(2)
    return False


def _full_data(settings: DemoSettings, subjects: dict[str, str]) -> None:
    """Jeu complet du local, par l'API qui vient de démarrer (ADR-0051). Une seule fois : le
    jeu local ne recommence pas quand ses pôles existent déjà."""
    if not _wait_for_api(settings.demo_api_url):
        logger.error("Jeu de démonstration non fait : l'API ne répond pas")
        return
    seeder = seed.seed(subjects, settings, settings.demo_api_url, domain=EMAIL_DOMAIN)
    if seeder.done:
        engine = create_engine(settings.app_database_url(), hide_parameters=True)
        try:
            with Session(engine) as db, db.begin():
                _event(
                    db,
                    "demo.fixture.imported",
                    "demo_fixture",
                    None,
                    {
                        "set": "render-demo-data",
                        "version": FIXTURE_VERSION,
                        "steps": len(seeder.done),
                    },
                )
        finally:
            engine.dispose()
    logger.info("demo.data : %d étapes faites, %d non faites", len(seeder.done), len(seeder.failed))


def main() -> int:
    configure_logging()
    settings = DemoSettings()
    try:
        check(settings)
    except DemoRefusedError as exc:
        logger.info("Comptes de démonstration non importés : %s", exc)
        return 0 if not settings.demo_accounts else 1
    try:
        identities = DemoIdentities(settings)
    except DemoRefusedError as exc:
        logger.error("Comptes de démonstration non importés : %s", exc)
        return 1
    try:
        subjects = {p.username: identities.ensure(p, settings.demo_password) for p in PEOPLE}
    except ZitadelConfigError as exc:
        logger.error("Comptes Zitadel de démonstration impossibles : %s", exc)
        return 1
    finally:
        identities.close()
    if settings.demo_data:
        _full_data(settings, subjects)
    engine = create_engine(settings.app_database_url(), hide_parameters=True)
    try:
        with Session(engine) as db, db.begin():
            outcome = import_accounts(db, subjects, datetime.now(UTC))
    finally:
        engine.dispose()
    logger.info(
        "demo.accounts : %d créés, %d déjà présents, %d rôles attribués",
        outcome.accounts_created,
        outcome.accounts_reused,
        outcome.assignments_created,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
