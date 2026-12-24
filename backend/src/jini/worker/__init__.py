"""Worker : tâches planifiées de Jini (SPEC §12.1), même image que l'API.

Tâches : conservation des données techniques (#49), ancrage et vérification quotidiens des
chaînes, et ancrage immédiat des demandes en attente, examiné chaque minute (#14, ADR-0025).

Planificateur en quelques lignes plutôt qu'une dépendance : il attend le prochain créneau de la
tâche la plus proche, la lance, et survit à un échec (journalisé, retenté au créneau suivant).
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

logger = logging.getLogger("jini.worker")


def next_run(now: datetime, *, hour: int) -> datetime:
    """Prochain créneau quotidien strictement après `now`."""
    slot = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    return slot if slot > now else slot + timedelta(days=1)


def next_minute(now: datetime) -> datetime:
    """Prochaine minute pleine strictement après `now`."""
    return now.replace(second=0, microsecond=0) + timedelta(minutes=1)


def next_hour(now: datetime) -> datetime:
    """Prochaine heure pleine strictement après `now`."""
    return now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)


def daily(hour: int) -> Callable[[datetime], datetime]:
    return lambda now: next_run(now, hour=hour)


@dataclass(frozen=True)
class Job:
    name: str
    run: Callable[[datetime], object]
    # Prochain créneau strictement après l'instant donné.
    next_after: Callable[[datetime], datetime]


def run_schedule(
    jobs: Sequence[Job],
    *,
    clock: Callable[[], datetime],
    sleep: Callable[[float], object],
    should_stop: Callable[[], bool],
) -> None:
    start = clock()
    due = {job.name: job.next_after(start) for job in jobs}
    by_name = {job.name: job for job in jobs}
    while not should_stop():
        # À créneau égal, l'ordre de la liste décide.
        name = min(due, key=lambda n: (due[n], [j.name for j in jobs].index(n)))
        slot = due[name]
        sleep((slot - clock()).total_seconds())
        if should_stop():
            return
        try:
            by_name[name].run(slot)
        except Exception:
            # Détails dans le journal technique ; la tâche repasse à son créneau suivant.
            logger.exception("Tâche planifiée en échec : %s", name)
        due[name] = by_name[name].next_after(max(clock(), slot))


def run_forever(
    job: Callable[[datetime], object],
    *,
    hour: int,
    clock: Callable[[], datetime],
    sleep: Callable[[float], object],
    should_stop: Callable[[], bool],
) -> None:
    """Une seule tâche quotidienne (forme d'origine, #49)."""
    run_schedule([Job("job", job, daily(hour))], clock=clock, sleep=sleep, should_stop=should_stop)
