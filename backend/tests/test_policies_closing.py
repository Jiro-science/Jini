"""Clôture mensuelle calendaire (§4.5) : tableaux de cas (D24)."""

from datetime import date

import pytest

from jini.policies.closing import (
    accounting_month,
    closes_on,
    correction_month,
    entry_month,
    first_open,
    is_closed,
)

OCT = date(2026, 10, 1)


@pytest.mark.parametrize(
    ("today", "lag", "closed"),
    [
        (date(2026, 11, 30), 1, False),  # fin du mois M+1 : encore ouvert ce jour-là
        (date(2026, 12, 1), 1, True),  # le lendemain : figé
        (date(2026, 12, 31), 2, False),  # délai réglé à 2 mois
        (date(2027, 1, 1), 2, True),
        (date(2026, 11, 1), 0, True),  # délai nul : figé dès la fin du mois
    ],
)
def test_is_closed(today: date, lag: int, closed: bool) -> None:
    assert is_closed(OCT, today, lag) is closed


def test_closes_on_and_first_open() -> None:
    assert closes_on(date(2026, 12, 15), 1) == date(2027, 2, 1)  # passage d'année
    assert first_open(date(2026, 12, 3), 1) == date(2026, 11, 1)
    assert first_open(date(2027, 1, 20), 1) == date(2026, 12, 1)


@pytest.mark.parametrize(
    ("spent_on", "approved_on", "expected"),
    [
        (date(2026, 10, 12), date(2026, 11, 5), date(2026, 10, 1)),  # octobre encore ouvert
        (date(2026, 10, 12), date(2026, 12, 2), date(2026, 11, 1)),  # octobre figé : novembre
        (date(2026, 8, 3), date(2026, 12, 2), date(2026, 11, 1)),
    ],
)
def test_accounting_month(spent_on: date, approved_on: date, expected: date) -> None:
    assert accounting_month(spent_on, approved_on, 1) == expected


def test_entries_and_corrections() -> None:
    assert entry_month(date(2026, 10, 1), date(2026, 11, 20), 1) == OCT
    assert entry_month(date(2026, 10, 1), date(2026, 12, 1), 1) is None
    assert correction_month(OCT, date(2026, 11, 20), 1) == OCT
    assert correction_month(OCT, date(2026, 12, 5), 1) == date(2026, 11, 1)
