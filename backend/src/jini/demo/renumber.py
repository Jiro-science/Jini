"""Démo Render : la migration propre à la démo change de numéro, sans rien supprimer.

Le suivi des imports a porté `0041`, puis `0053`, deux numéros que `main` a pris ensuite. Il porte
désormais `0052d` : les numéros de `main` ne changent plus dans la démo. Une base déjà en ligne est
renotée d'après ce qu'elle contient vraiment, puis `alembic upgrade head` applique ce qui manque :
- `0041` sans la `0041` de `main` : `0040` ;
- `0054` sans les corrections de dépense (`0054` de `main`) : elle s'arrête aux sujets, `0053` ;
- `0053` sans les sujets (`0053` de `main`) : elle s'arrête au suivi des imports, `0052d`.
Lancé par `start-render.sh` avant les migrations ; sans effet partout ailleurs.
"""

import logging

from sqlalchemy import Connection, create_engine, text

from jini.config import get_settings
from jini.log_config import configure_logging

logger = logging.getLogger("jini.demo_renumber")


def renumber(connection: Connection) -> bool:
    def there(table: str) -> bool:
        return connection.scalar(text("SELECT to_regclass(:t)"), {"t": table}) is not None

    if not there("jini.alembic_version") or not there("jini.demo_fixture_runs"):
        return False
    version = connection.scalar(text("SELECT version_num FROM jini.alembic_version"))
    titled = connection.scalar(
        text(
            "SELECT count(*) FROM pg_attribute WHERE attrelid = to_regclass('jini.messages') "
            "AND attname = 'title' AND NOT attisdropped"
        )
    )
    if version == "0041" and not there("jini.vault_reading_requests"):
        real = "0040"
    elif version == "0054" and not there("jini.expense_corrections"):
        real = "0053"
    elif version == "0053" and not titled:
        real = "0052d"
    else:
        return False
    connection.execute(text("UPDATE jini.alembic_version SET version_num = :v"), {"v": real})
    return True


def main() -> None:
    configure_logging()
    settings = get_settings()
    if "demo" not in settings.db_name.lower():
        return
    engine = create_engine(settings.migrator_database_url(), hide_parameters=True)
    try:
        with engine.begin() as connection:
            if renumber(connection):
                logger.info("Démo : base renotée avant les migrations de main")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
