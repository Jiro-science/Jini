"""Démo Render : la migration propre à la démo change de numéro, sans rien supprimer.

`main` a sa propre migration `0041` ; celle de la démo (suivi des imports) porte désormais `0053`.
Une base de démo d'avant est donc notée `0041` sans avoir la `0041` de `main`. On la remet à
`0040` : `alembic upgrade head` applique ensuite tout ce qui lui manque, et `0053` garde les tables
de suivi déjà là. Lancé par `start-render.sh` avant les migrations ; sans effet partout ailleurs.
"""

import logging

from sqlalchemy import Connection, create_engine, text

from jini.config import get_settings
from jini.log_config import configure_logging

logger = logging.getLogger("jini.demo_renumber")


def renumber(connection: Connection) -> bool:
    def there(table: str) -> bool:
        return connection.scalar(text("SELECT to_regclass(:t)"), {"t": table}) is not None

    if (
        not there("jini.alembic_version")
        or not there("jini.demo_fixture_runs")
        or there("jini.vault_reading_requests")
    ):
        return False
    changed = connection.execute(
        text("UPDATE jini.alembic_version SET version_num = '0040' WHERE version_num = '0041'")
    )
    return changed.rowcount == 1


def main() -> None:
    configure_logging()
    settings = get_settings()
    if "demo" not in settings.db_name.lower():
        return
    engine = create_engine(settings.migrator_database_url())
    try:
        with engine.begin() as connection:
            if renumber(connection):
                logger.info("Démo : base remise au numéro 0040 avant les migrations de main")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
