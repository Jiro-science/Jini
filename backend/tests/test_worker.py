"""Planification du worker (ticket #49) : la conservation tourne chaque jour à heure fixe (UTC)."""

from datetime import UTC, datetime

import pytest

from jini.worker import next_run, run_forever


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 11, 10, 1, 0, tzinfo=UTC), datetime(2026, 11, 10, 2, 0, tzinfo=UTC)),
        (datetime(2026, 11, 10, 2, 0, tzinfo=UTC), datetime(2026, 11, 11, 2, 0, tzinfo=UTC)),
        (datetime(2026, 11, 10, 23, 59, tzinfo=UTC), datetime(2026, 11, 11, 2, 0, tzinfo=UTC)),
        (datetime(2026, 12, 31, 3, 0, tzinfo=UTC), datetime(2027, 1, 1, 2, 0, tzinfo=UTC)),
    ],
    ids=["avant-l-heure", "a-l-heure", "fin-de-journee", "fin-d-annee"],
)
def test_next_run_is_the_next_daily_slot(now: datetime, expected: datetime) -> None:
    assert next_run(now, hour=2) == expected


def test_worker_runs_the_job_each_day_and_survives_a_failure() -> None:
    instants = iter(
        [
            datetime(2026, 11, 10, 1, 0, tzinfo=UTC),  # démarrage
            datetime(2026, 11, 10, 2, 0, tzinfo=UTC),  # 1er passage (échoue)
            datetime(2026, 11, 11, 2, 0, tzinfo=UTC),  # 2e passage
        ]
    )
    current = next(instants)
    runs: list[datetime] = []
    waits: list[float] = []

    def clock() -> datetime:
        return current

    def sleep(seconds: float) -> None:
        nonlocal current
        waits.append(seconds)
        current = next(instants)

    def job(instant: datetime) -> None:
        runs.append(instant)
        if len(runs) == 1:
            raise RuntimeError("base indisponible")

    run_forever(job, hour=2, clock=clock, sleep=sleep, should_stop=lambda: len(runs) >= 2)

    assert runs == [
        datetime(2026, 11, 10, 2, 0, tzinfo=UTC),
        datetime(2026, 11, 11, 2, 0, tzinfo=UTC),
    ]
    assert waits == [3600.0, 86400.0]
