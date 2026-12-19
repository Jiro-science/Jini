"""Jeu de démonstration (porteur, 18/11/2026) : toutes ses étapes passent par l'API réelle. Une
règle qui change et casse le jeu se voit ici, pas le jour où quelqu'un l'essaie."""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from jini.demo import seed
from jini.identity.sessions import COOKIE_SESSION
from jini.mail import MemorySender
from jini.signatures import certificate

from .login_support import Clock
from .test_files import store as store

# En ajout seul ou mises à jour en continu : rien n'y est repris après le test.
KEPT = ("alembic_version", "audit_", "anchor", "integrity_", "chain_")


@pytest.fixture
def leave_no_trace(migrator_engine: Engine, migrated_db: None) -> Iterator[None]:
    """Retire ensuite les lignes créées pendant le test, en suivant les clés étrangères."""
    with migrator_engine.begin() as c:
        start = c.execute(text("SELECT txid_current()")).scalar_one()
        tables = c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'jini'"))
        left = [t for t in tables.scalars() if not t.startswith(KEPT)]
    yield
    while left:
        refused = []
        for table in left:
            try:
                with migrator_engine.begin() as c:
                    c.execute(
                        text(
                            f"DELETE FROM jini.{table} "  # noqa: S608 (nom lu dans le catalogue)
                            "WHERE xmin::text::bigint > :start"
                        ),
                        {"start": start},
                    )
            except DBAPIError:
                refused.append(table)
        assert len(refused) < len(left), refused
        left = refused


@pytest.mark.usefixtures("leave_no_trace", "store")
def test_every_step_of_the_demo_data_goes_through(application: Any, monkeypatch: Any) -> None:
    # Les sessions du jeu s'ouvrent à l'heure réelle : celle de l'API doit avancer aussi.
    monkeypatch.setattr(Clock, "__call__", lambda _self: datetime.now(UTC))
    settings = application.state.settings
    application.state.mail_sender = MemorySender(settings)
    monkeypatch.setattr(
        "jini.documents.routes.convert", lambda *_: certificate.render(["Acte fictif"])
    )

    def connect(self: seed.Api, _base: str, token: str, csrf: str) -> None:
        self.http = TestClient(
            application,
            base_url="https://jini.test",
            headers={"Cookie": f"{COOKIE_SESSION}={token}", "X-CSRF-Token": csrf},
        )

    monkeypatch.setattr(seed.Api, "__init__", connect)
    subjects = {p.username: f"demo-{p.username}" for p in seed.PEOPLE}
    result = seed.seed(subjects, settings, "")
    assert result.failed == []
    assert len(result.done) >= 14
    # Une seconde exécution ne recrée rien.
    assert seed.seed(subjects, settings, "").done == []
