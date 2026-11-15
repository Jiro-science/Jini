"""Support des tests de l'initialisation : faux Zitadel, fichier d'exemple, nettoyage."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, text

from jini.identity.zitadel_config import ZitadelConfigError
from jini.mail import InvitationCode


class FakeAccounts:
    """Faux Zitadel : un compte par adresse, des comptes activés au choix, des pannes au choix."""

    def __init__(self) -> None:
        self.subjects: dict[str, str] = {}
        self.activated: set[str] = set()
        self.broken_invitations: set[str] = set()

    def ensure_person(self, given_name: str, family_name: str, email: str) -> str:
        return self.subjects.setdefault(email, str(10**17 + len(self.subjects) + 1))

    def is_activated(self, subject: str) -> bool:
        return subject in self.activated

    def invitation_code(self, subject: str) -> InvitationCode:
        if subject in self.broken_invitations:
            raise ZitadelConfigError("POST invite_code", 500, "TEST")
        return InvitationCode("AB12CD")


def bootstrap_file(tag: str) -> bytes:
    return f"""
departments = ["Direction {tag}", "Finance {tag}"]

[[people]]
given_name = "Awa"
family_name = "Présidente"
email = "awa-{tag}@example.org"
functions = [{{ function = "president", since = 2024-03-01, department = "Direction {tag}" }}]
capacities = [{{ capacity = "founder", since = 2023-01-15 }}]

[[people]]
given_name = "Bilal"
family_name = "Fondateur"
email = "bilal-{tag}@example.org"
capacities = [{{ capacity = "founder", since = 2023-01-15 }}]

[[people]]
given_name = "Chloé"
family_name = "Finance"
email = "chloe-{tag}@example.org"
functions = [{{ function = "finance", since = 2025-06-01, department = "Finance {tag}" }}]

[[people]]
given_name = "Dimitri"
family_name = "Admin"
email = "dimitri-{tag}@example.org"
functions = [{{ function = "tech_admin", since = 2026-11-01 }}]
capacities = [{{ capacity = "founder", since = 2023-01-15 }}]
""".encode()


def _clean(migrator_engine: Engine) -> None:
    """Retire toutes les données d'initialisation (le rôle applicatif ne peut pas supprimer)."""
    with migrator_engine.begin() as c:
        c.execute(text("DELETE FROM jini.bootstrap_reviews"))
        c.execute(text("DELETE FROM jini.anchor_requests WHERE reason = 'bootstrap.executed'"))
        ids = [
            row[0]
            for row in c.execute(
                text(
                    "SELECT user_id FROM jini.function_assignments "
                    "WHERE bootstrap_run_id IS NOT NULL UNION "
                    "SELECT user_id FROM jini.capacity_assignments "
                    "WHERE bootstrap_run_id IS NOT NULL"
                )
            )
        ]
        departments = [
            row[0]
            for row in c.execute(
                text(
                    "SELECT department_id FROM jini.function_assignments "
                    "WHERE bootstrap_run_id IS NOT NULL AND department_id IS NOT NULL"
                )
            )
        ]
        c.execute(text("DELETE FROM jini.function_assignments WHERE bootstrap_run_id IS NOT NULL"))
        c.execute(text("DELETE FROM jini.capacity_assignments WHERE bootstrap_run_id IS NOT NULL"))
        c.execute(text("DELETE FROM jini.bootstrap_runs"))
        for user_id in set(ids):
            c.execute(text("DELETE FROM jini.sessions WHERE user_id = :u"), {"u": user_id})
            c.execute(text("DELETE FROM jini.person_profiles WHERE user_id = :u"), {"u": user_id})
            c.execute(text("DELETE FROM jini.users WHERE id = :u"), {"u": user_id})
        for department_id in set(departments):
            c.execute(text("DELETE FROM jini.departments WHERE id = :d"), {"d": department_id})


@pytest.fixture
def bootstrap_clean(migrator_engine: Engine, migrated_db: None) -> Iterator[None]:
    _clean(migrator_engine)
    yield
    _clean(migrator_engine)
