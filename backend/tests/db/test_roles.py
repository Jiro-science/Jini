"""Le rôle applicatif lit, insère et met à jour, mais ne supprime ni ne modifie le schéma."""

from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import ProgrammingError

INSERT_ROW = text(
    "INSERT INTO jini.demo_notes (label, amount, currency, amount_xaf) "
    "VALUES ('test', 100.50, 'EUR', 65923.68) RETURNING id"
)


@pytest.fixture
def app_connection(app_engine: Engine) -> Iterator[Connection]:
    with app_engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


def test_app_role_inserts_reads_and_updates(app_connection: Connection) -> None:
    identifier = app_connection.execute(INSERT_ROW).scalar_one()
    app_connection.execute(
        text("UPDATE jini.demo_notes SET label = 'modified' WHERE id = :id"), {"id": identifier}
    )

    line = app_connection.execute(
        text("SELECT label, amount FROM jini.demo_notes WHERE id = :id"), {"id": identifier}
    ).one()

    assert line.label == "modified"
    assert line.amount == Decimal("100.50")


@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM jini.demo_notes",
        "TRUNCATE jini.demo_notes",
        "DROP TABLE jini.demo_notes",
        "ALTER TABLE jini.demo_notes ADD COLUMN pirate text",
        "CREATE TABLE jini.pirate (id int)",
        "CREATE TABLE public.pirate (id int)",
        "SELECT * FROM jini.alembic_version",
        "UPDATE jini.alembic_version SET version_num = 'pirate'",
    ],
)
def test_app_role_is_denied(app_connection: Connection, query: str) -> None:
    with pytest.raises(ProgrammingError, match=r"permission denied|must be owner"):
        app_connection.execute(text(query))


# --- Rôle de purge (ADR-0010) : DELETE uniquement sur les tables techniques. ---

ENDED_SESSION = text(
    "WITH u AS (INSERT INTO jini.users (idp_subject) VALUES (:sub) RETURNING id) "
    "INSERT INTO jini.sessions (token_hash, csrf_token, user_id, created_at, last_seen_at, "
    "expires_at, ended_at, end_reason) "
    "SELECT :digest, 'csrf', u.id, now(), now(), now(), now(), 'logout' FROM u RETURNING id"
)


@pytest.fixture
def purge_connection(purge_engine: Engine) -> Iterator[Connection]:
    with purge_engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


def test_app_role_does_not_delete_sessions(app_connection: Connection) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"):
        app_connection.execute(text("DELETE FROM jini.sessions"))


def test_purge_role_deletes_technical_tables(migrator_engine: Engine, purge_engine: Engine) -> None:
    # Le rôle des migrations (propriétaire) prépare et nettoie : l'application ne supprime rien.
    with migrator_engine.begin() as connection:
        identifier = connection.execute(
            ENDED_SESSION, {"sub": "purge-test", "digest": b"" * 32}
        ).scalar_one()
    try:
        with purge_engine.begin() as connection:
            deleted = connection.execute(
                text("DELETE FROM jini.sessions WHERE id = :id"), {"id": identifier}
            ).rowcount
            connection.execute(text("DELETE FROM jini.login_requests WHERE false"))
        assert deleted == 1
    finally:
        with migrator_engine.begin() as connection:
            connection.execute(text("DELETE FROM jini.sessions WHERE id = :id"), {"id": identifier})
            connection.execute(text("DELETE FROM jini.users WHERE idp_subject = 'purge-test'"))


@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM jini.users",
        "SELECT * FROM jini.users",
        "DELETE FROM jini.demo_notes",
        "UPDATE jini.sessions SET csrf_token = 'pirate'",
        "INSERT INTO jini.login_requests (state, created_at, expires_at) "
        "VALUES ('pirate', now(), now())",
        "TRUNCATE jini.sessions",
        "DROP TABLE jini.sessions",
    ],
)
def test_purge_role_is_denied_elsewhere(purge_connection: Connection, query: str) -> None:
    with pytest.raises(ProgrammingError, match=r"permission denied|must be owner"):
        purge_connection.execute(text(query))
