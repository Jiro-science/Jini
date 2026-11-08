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
