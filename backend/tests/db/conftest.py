"""Fixtures des tests d'intégration PostgreSQL (couture 1 côté données).

La base de test est le service jetable `db-test` de compose.test.yaml (base `jini_test`, données
en mémoire), jamais la base de la pile : un garde-fou le vérifie avant tout accès (#57).
Sans base disponible, ces tests sont ignorés en local ; en CI, JINI_REQUIRE_DB=1 les rend
obligatoires pour qu'un oubli de base ne passe jamais pour un succès.
"""

import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError

from jini.config import Settings

from .bootstrap_support import bootstrap_clean  # noqa: F401
from .capital_support import clean_capital, team  # noqa: F401
from .guard import MARKER_SETTING, NotATestDatabaseError, check_test_database

# Fixtures de connexion, partagées par les tests de connexion et de droits.
from .login_support import (  # noqa: F401
    application,
    assign,
    client,
    clock,
    create_user,
    idp,
    passkeys,
)

BACKEND = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        db_host=os.environ.get("JINI_DB_HOST", "127.0.0.1"),
        db_port=int(os.environ.get("JINI_DB_PORT", "55433")),
        db_name=os.environ.get("JINI_DB_NAME", "jini_test"),
    )


@pytest.fixture(scope="session")
def migrator_engine(settings: Settings) -> Iterator[Engine]:
    if settings.db_migrator_password is None or settings.db_app_password is None:
        _db_unavailable("mots de passe de base absents (JINI_DB_*_PASSWORD)")
    engine = create_engine(settings.migrator_database_url())
    try:
        with engine.connect() as connection:
            name = connection.execute(text("SELECT current_database()")).scalar_one()
            marker = connection.execute(
                text("SELECT current_setting(:setting, true)"), {"setting": MARKER_SETTING}
            ).scalar_one()
    except OperationalError as exc:
        _db_unavailable(f"base injoignable ({exc.__class__.__name__})")
    try:
        check_test_database(name=name, marker=marker)
    except NotATestDatabaseError as exc:
        # Jamais un simple « ignoré » : viser une autre base est une erreur grave.
        engine.dispose()
        pytest.exit(str(exc), returncode=2)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def alembic_config(settings: Settings, migrator_engine: Engine) -> Config:
    config = Config(os.path.join(BACKEND, "alembic.ini"))
    config.attributes["connection_url"] = settings.migrator_database_url()
    return config


@pytest.fixture(scope="session")
def migrated_db(alembic_config: Config) -> None:
    command.upgrade(alembic_config, "head")


@pytest.fixture
def purge_engine(settings: Settings, migrated_db: None) -> Iterator[Engine]:
    engine = create_engine(settings.purge_database_url())
    yield engine
    engine.dispose()


@pytest.fixture
def app_engine(settings: Settings, migrated_db: None) -> Iterator[Engine]:
    engine = create_engine(settings.app_database_url())
    yield engine
    engine.dispose()


def _db_unavailable(reason: str) -> None:
    if os.environ.get("JINI_REQUIRE_DB") == "1":
        pytest.fail(f"Base de test obligatoire mais indisponible : {reason}")
    pytest.skip(f"Base de test indisponible : {reason}")
