"""Le rôle applicatif lit, insère et met à jour, mais ne supprime ni ne modifie le schéma."""

from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import ProgrammingError

INSERTION = text(
    "INSERT INTO jini.demo_notes (libelle, montant, devise, montant_xaf) "
    "VALUES ('test', 100.50, 'EUR', 65923.68) RETURNING id"
)


@pytest.fixture
def connexion_app(app_engine: Engine) -> Iterator[Connection]:
    with app_engine.connect() as connexion:
        transaction = connexion.begin()
        yield connexion
        transaction.rollback()


def test_le_role_applicatif_insere_lit_et_met_a_jour(connexion_app: Connection) -> None:
    identifiant = connexion_app.execute(INSERTION).scalar_one()
    connexion_app.execute(
        text("UPDATE jini.demo_notes SET libelle = 'modifié' WHERE id = :id"), {"id": identifiant}
    )

    ligne = connexion_app.execute(
        text("SELECT libelle, montant FROM jini.demo_notes WHERE id = :id"), {"id": identifiant}
    ).one()

    assert ligne.libelle == "modifié"
    assert ligne.montant == Decimal("100.50")


@pytest.mark.parametrize(
    "requete",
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
def test_le_role_applicatif_est_refuse(connexion_app: Connection, requete: str) -> None:
    with pytest.raises(ProgrammingError, match=r"permission denied|must be owner"):
        connexion_app.execute(text(requete))


# --- Rôle de purge (ADR-0010) : DELETE uniquement sur les tables techniques. ---

SESSION_TERMINEE = text(
    "WITH u AS (INSERT INTO jini.users (idp_subject) VALUES (:sub) RETURNING id) "
    "INSERT INTO jini.sessions (token_hash, csrf_token, user_id, created_at, last_seen_at, "
    "expires_at, ended_at, end_reason) "
    "SELECT :empreinte, 'csrf', u.id, now(), now(), now(), now(), 'logout' FROM u RETURNING id"
)


@pytest.fixture
def connexion_purge(purge_engine: Engine) -> Iterator[Connection]:
    with purge_engine.connect() as connexion:
        transaction = connexion.begin()
        yield connexion
        transaction.rollback()


def test_le_role_applicatif_ne_supprime_pas_les_sessions(connexion_app: Connection) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"):
        connexion_app.execute(text("DELETE FROM jini.sessions"))


def test_le_role_de_purge_supprime_les_tables_techniques(
    migrator_engine: Engine, purge_engine: Engine
) -> None:
    # Le rôle des migrations (propriétaire) prépare et nettoie : l'application ne supprime rien.
    with migrator_engine.begin() as connexion:
        identifiant = connexion.execute(
            SESSION_TERMINEE, {"sub": "purge-test", "empreinte": b"" * 32}
        ).scalar_one()
    try:
        with purge_engine.begin() as connexion:
            supprimees = connexion.execute(
                text("DELETE FROM jini.sessions WHERE id = :id"), {"id": identifiant}
            ).rowcount
            connexion.execute(text("DELETE FROM jini.login_requests WHERE false"))
        assert supprimees == 1
    finally:
        with migrator_engine.begin() as connexion:
            connexion.execute(text("DELETE FROM jini.sessions WHERE id = :id"), {"id": identifiant})
            connexion.execute(text("DELETE FROM jini.users WHERE idp_subject = 'purge-test'"))


@pytest.mark.parametrize(
    "requete",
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
def test_le_role_de_purge_est_refuse_ailleurs(connexion_purge: Connection, requete: str) -> None:
    with pytest.raises(ProgrammingError, match=r"permission denied|must be owner"):
        connexion_purge.execute(text(requete))
