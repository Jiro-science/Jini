"""Worker : `python -m jini.worker` (service Compose `worker`)."""

import logging
import signal
import threading
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType

from sqlalchemy import create_engine, text

from jini.config import get_settings
from jini.log_config import configure_logging
from jini.retention import run_retention
from jini.worker import run_forever

logger = logging.getLogger("jini.worker")

# Marqueur lu par le contrôle de santé du conteneur : tmpfs propre au worker, réservé à son
# utilisateur (compose.yaml).
READY_FILE = Path("/run/jini-worker/ready")


def main() -> None:
    configure_logging()
    settings = get_settings()
    app_engine = create_engine(settings.app_database_url(), pool_pre_ping=True)
    purge_engine = create_engine(settings.purge_database_url(), pool_pre_ping=True)
    stop = threading.Event()

    # Arrêt propre sur SIGTERM (docker stop) : l'attente en cours est interrompue.
    def request_stop(_signum: int, _frame: FrameType | None) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    # Prêt seulement si la base répond aux deux rôles : une erreur de configuration se voit
    # au démarrage, pas à 2 h du matin.
    for engine in (app_engine, purge_engine):
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    READY_FILE.touch()

    def retention(_slot: datetime) -> None:
        run_retention(app_engine, purge_engine, settings, datetime.now(UTC))

    logger.info(
        "Worker démarré : conservation chaque jour à %02d h UTC", settings.retention_hour_utc
    )
    try:
        run_forever(
            retention,
            hour=settings.retention_hour_utc,
            clock=lambda: datetime.now(UTC),
            sleep=lambda seconds: stop.wait(max(seconds, 0)),
            should_stop=stop.is_set,
        )
    finally:
        app_engine.dispose()
        purge_engine.dispose()
        logger.info("Worker arrêté")


if __name__ == "__main__":
    main()
