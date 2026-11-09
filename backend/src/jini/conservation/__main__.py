"""Commande de conservation : `python -m jini.conservation`."""

from datetime import UTC, datetime

from sqlalchemy import create_engine

from jini.config import get_settings
from jini.conservation import purger, terminer_sessions_expirees
from jini.journalisation import configurer_journalisation


def main() -> None:
    configurer_journalisation()
    settings = get_settings()
    maintenant = datetime.now(UTC)
    moteur_app = create_engine(settings.app_database_url())
    moteur_purge = create_engine(settings.purge_database_url())
    try:
        terminer_sessions_expirees(moteur_app, settings, maintenant)
        purger(moteur_purge, settings, maintenant)
    finally:
        moteur_app.dispose()
        moteur_purge.dispose()


if __name__ == "__main__":
    main()
