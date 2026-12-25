"""Jeu de démonstration (porteur, 18/11/2026) : toutes ses étapes passent par l'API réelle. Une
règle qui change et casse le jeu se voit ici, pas le jour où quelqu'un l'essaie."""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from jini.demo import reset, seed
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


def check_roles(settings: Any, ids: dict[str, Any]) -> None:
    """Chaque rôle a quelque chose à voir : sans action effective, un associé n'a aucun droit."""
    engine = create_engine(settings.app_database_url())
    seeder = seed.Seeder(engine, settings, "")
    seeder.ids = ids
    try:
        shares = {"president": 250, "fondatrice": 350, "fondateur": 250, "associe": 150}
        for username, owned in shares.items():
            api = seeder.as_(username)
            todo = api.get("/todo")["dashboard"]
            assert (todo["my_shares"], todo["total_shares"]) == (owned, 1000), username
            held = {p["shares"] for p in api.get("/capital")["positions"]}
            assert held == set(shares.values()), username
        # Transparence : chacun des fondateurs voit les apports de tous, l'associé les siens.
        for username, everyone in (("fondateur", True), ("associe", False)):
            view = seeder.as_(username).get("/capital/contributions")
            assert view["everyone"] is everyone and len(view["stages"]) == (2 if everyone else 1)
            for stage in view["stages"]:
                for line in stage["contributions"]:
                    assert line["payments"] and all(p["files"] for p in line["payments"])
        for username in ("finance", "fondatrice", "president"):
            month = datetime.now(UTC).strftime("%Y-%m")
            report = seeder.as_(username).get(f"/monthly-report?month={month}")
            assert float(report["revenues_xaf"]) > 0
            assert float(report["expenses_xaf"]) > 0
    finally:
        seeder.close()
        engine.dispose()


# Requêtes SQL au plus pour ouvrir chaque page (#247). Le jeu a plusieurs lignes partout : une
# requête par ligne, ou une règle relue à chaque étape, dépasse aussitôt.
READS = {
    "/me": 10,
    "/todo": 62,
    "/messaging": 55,
    "/messaging/unread": 22,
    "/messaging/activity": 30,
    "/expenses": 30,
    "/expense-requests": 38,
    "/expense-requests/choices": 20,
    "/expense-payees": 14,
    "/expenses/summary": 12,
    "/capital": 25,
    "/capital/contributions": 20,
    "/objectives": 20,
    "/decisions": 20,
    "/commitments": 20,
    "/assets": 32,
    "/vault": 20,
    "/partners": 20,
    "/revenues": 12,
    "/loans": 20,
    "/signatures": 16,
    "/directory": 12,
    "/dividends": 26,
    "/statutes": 22,
    "/templates": 12,
}


def check_reads(settings: Any, ids: dict[str, Any]) -> None:
    engine = create_engine(settings.app_database_url())
    seeder = seed.Seeder(engine, settings, "")
    seeder.ids = ids
    counted: list[str] = []

    def count(_c: Any, _cursor: Any, statement: str, *_: Any) -> None:
        counted.append(statement)

    event.listen(Engine, "before_cursor_execute", count)
    try:
        too_many = {}
        for username in ("president", "finance", "salarie"):
            api = seeder.as_(username)
            # La première ouverture crée ce qui manque (équipes, réglages de lecture).
            api.http.get("/api/messaging")
            for path, most in READS.items():
                counted.clear()
                assert api.http.get(f"/api{path}").status_code in (200, 403), path
                if len(counted) > most:
                    too_many[username, path] = len(counted)
        assert too_many == {}
    finally:
        event.remove(Engine, "before_cursor_execute", count)
        seeder.close()
        engine.dispose()


@pytest.mark.usefixtures("leave_no_trace", "store")
def test_every_step_of_the_demo_data_goes_through(
    application: Any, monkeypatch: Any, alembic_config: Config, migrator_engine: Engine
) -> None:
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
    check_roles(settings, result.ids)
    check_reads(settings, result.ids)
    # Une seconde exécution ne recrée rien.
    assert seed.seed(subjects, settings, "").done == []

    # Remise à zéro de la démo Render sur une base pleine (échec du 23/12/2026) : annuler les
    # migrations remet d'anciennes contraintes, que ces données ne respectent pas.
    with pytest.raises(IntegrityError):
        command.downgrade(alembic_config, "base")
    with migrator_engine.begin() as c:
        reset.empty(c)
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    with migrator_engine.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM jini.users")) == 0


def test_demo_seed_refuses_server_environment_before_zitadel(
    monkeypatch: Any,
) -> None:
    """Le seed local ne doit jamais contacter Zitadel depuis staging/production."""
    from types import SimpleNamespace

    from pydantic import SecretStr

    settings = SimpleNamespace(
        environment="staging",
        demo_password=SecretStr("unused"),
        seed_api_url="https://api.demo.invalid",
    )
    monkeypatch.setattr(seed, "SeedSettings", lambda: settings)
    monkeypatch.setattr(
        seed,
        "Zitadel",
        lambda *_args, **_kwargs: pytest.fail("Zitadel ne doit pas être contacté hors local"),
    )

    assert seed.main([]) == 1


def test_demo_seed_refuses_missing_password_before_zitadel(
    monkeypatch: Any,
) -> None:
    """Une configuration locale incomplète ne doit pas déclencher d'appel externe."""
    from types import SimpleNamespace

    from pydantic import SecretStr

    settings = SimpleNamespace(
        environment="local",
        demo_password=SecretStr(""),
        seed_api_url="http://api:8000",
    )
    monkeypatch.setattr(seed, "SeedSettings", lambda: settings)
    monkeypatch.setattr(
        seed,
        "Zitadel",
        lambda *_args, **_kwargs: pytest.fail("Zitadel ne doit pas être contacté sans secret"),
    )

    assert seed.main([]) == 1
