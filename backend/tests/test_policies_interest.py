"""Intérêts des prêts : méthodes et bases de jours paramétrables (tableaux de cas, D24)."""

from datetime import date
from decimal import Decimal

import pytest

from jini.policies.interest import Payment, add_months, interest_due, months_between

P = Decimal(1_000_000)
START = date(2026, 1, 15)


def due(
    method: str, as_of: date, payments: list[Payment] | None = None, basis: str = "30_360"
) -> Decimal:
    return interest_due(P, Decimal(1), method, basis, START, payments or [], as_of)


@pytest.mark.parametrize(
    ("start", "months", "expected"),
    [
        (date(2026, 1, 31), 1, date(2026, 2, 28)),  # fin de mois ramenée
        (date(2026, 1, 15), 12, date(2027, 1, 15)),
    ],
)
def test_add_months(start: date, months: int, expected: date) -> None:
    assert add_months(start, months) == expected


def test_day_counts() -> None:
    assert months_between(date(2026, 1, 15), date(2026, 3, 15), "30_360") == 2
    assert months_between(date(2026, 1, 1), date(2027, 1, 1), "actual_365") == 12


def test_none_by_default_and_without_rate() -> None:
    assert due("none", date(2027, 1, 15)) == 0
    assert interest_due(P, None, "simple", "30_360", START, [], date(2027, 1, 15)) == 0


def test_simple_interest_follows_the_outstanding_principal() -> None:
    assert due("simple", date(2026, 4, 15)) == Decimal(30_000)  # 3 mois x 1 %
    halved = [Payment(date(2026, 2, 15), "principal", Decimal(500_000))]
    # 1 mois sur 1 000 000 puis 2 mois sur 500 000.
    assert due("simple", date(2026, 4, 15), halved) == Decimal(20_000)


def test_interest_paid_reduces_what_is_due() -> None:
    paid = [Payment(date(2026, 3, 15), "interest", Decimal(15_000))]
    assert due("simple", date(2026, 4, 15), paid) == Decimal(15_000)
    overpaid = [Payment(date(2026, 2, 15), "interest", Decimal(99_000))]
    assert due("simple", date(2026, 3, 15), overpaid) == Decimal(10_000)


def test_compound_capitalises_each_month() -> None:
    # 1 000 000 x 1,01^3 - 1 000 000 = 30 301
    assert due("compound", date(2026, 4, 15)) == Decimal(30_301)
    assert due("compound", date(2026, 4, 15)) > due("simple", date(2026, 4, 15))
