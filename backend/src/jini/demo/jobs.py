"""Démo Render : les tâches de la messagerie que le service `worker` fait ailleurs.

Le worker n'est pas déployé sur la démo. Ici, seulement ce qui se voit en la testant : envois
prévus, rappels, et propriétaires des équipes et canaux privés. Rôle applicatif seulement, ni mail,
ni ancrage, ni purge. Lancé par `start-render.sh`, en arrière-plan de l'API.
"""

import logging
import signal
import threading
from datetime import UTC, datetime
from types import FrameType

from sqlalchemy import create_engine

import jini.db.models  # noqa: F401 (tous les modèles, pour les clés étrangères)
from jini.config import get_settings
from jini.log_config import configure_logging
from jini.messaging import later, ownership
from jini.worker import Job, next_minute, run_schedule

logger = logging.getLogger("jini.demo_jobs")


def main() -> None:
    configure_logging()
    settings = get_settings()
    if settings.environment == "production" or "demo" not in settings.db_name.lower():
        logger.info("Tâches de la démo non lancées : ce n'est pas une base de démonstration")
        return
    engine = create_engine(
        settings.app_database_url(), pool_pre_ping=True, pool_size=1, hide_parameters=True
    )
    stop = threading.Event()

    def request_stop(_signum: int, _frame: FrameType | None) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    run_schedule(
        [
            Job(
                "messaging_later",
                lambda _slot: later.run(engine, settings, datetime.now(UTC)),
                next_minute,
            ),
            Job(
                "messaging_owners",
                lambda _slot: ownership.settle_all(engine, datetime.now(UTC)),
                next_minute,
            ),
        ],
        clock=lambda: datetime.now(UTC),
        sleep=stop.wait,
        should_stop=stop.is_set,
    )


if __name__ == "__main__":
    main()
