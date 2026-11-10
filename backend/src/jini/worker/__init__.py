"""Worker : tâches planifiées de Jini (SPEC §12.1, ticket #49), même image que l'API.

Une seule tâche pour l'instant : la conservation des données techniques, chaque jour à l'heure
`retention_hour_utc` (UTC). Planificateur en quelques lignes plutôt qu'une dépendance : il attend
le prochain créneau, lance la tâche, et survit à un échec (journalisé, retenté le lendemain).
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

logger = logging.getLogger("jini.worker")


def next_run(now: datetime, *, hour: int) -> datetime:
    """Prochain créneau quotidien strictement après `now`."""
    slot = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    return slot if slot > now else slot + timedelta(days=1)


def run_forever(
    job: Callable[[datetime], object],
    *,
    hour: int,
    clock: Callable[[], datetime],
    sleep: Callable[[float], object],
    should_stop: Callable[[], bool],
) -> None:
    while not should_stop():
        slot = next_run(clock(), hour=hour)
        sleep((slot - clock()).total_seconds())
        if should_stop():
            return
        try:
            job(slot)
        except Exception:
            # Détails dans le journal technique ; le passage suivant a lieu le lendemain.
            logger.exception("Tâche planifiée en échec")
