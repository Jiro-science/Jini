"""Engagements récurrents (SPEC §6.D, RG-15) : tableaux de cas (D24)."""

from datetime import date
from decimal import Decimal

import pytest

from jini.policies.commitments import (
    CommitmentStatus,
    DatedAmount,
    Periodicity,
    amount_at,
    occurrences,
    pending_deadline,
    renewal_question_due,
    status,
    to_generate,
)

ACTIVE, SUSPENDED, STOPPED = (
    CommitmentStatus.ACTIVE,
    CommitmentStatus.SUSPENDED,
    CommitmentStatus.STOPPED,
)


@pytest.mark.parametrize(
    ("first", "periodicity", "until", "expected"),
    [
        (
            date(2026, 1, 31),
            Periodicity.MONTHLY,
            date(2026, 4, 30),
            [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)],
        ),
        (
            date(2026, 1, 15),
            Periodicity.QUARTERLY,
            date(2026, 12, 31),
            [date(2026, 1, 15), date(2026, 4, 15), date(2026, 7, 15), date(2026, 10, 15)],
        ),
        (
            date(2024, 2, 29),
            Periodicity.YEARLY,
            date(2026, 3, 1),
            [
                date(2024, 2, 29),
                date(2025, 2, 28),
                date(2026, 2, 28),
            ],
        ),
        (date(2026, 5, 1), Periodicity.MONTHLY, date(2026, 4, 30), []),
    ],
)
def test_occurrences(
    first: date, periodicity: Periodicity, until: date, expected: list[date]
) -> None:
    assert occurrences(first, periodicity, until) == expected


AMOUNTS = [
    DatedAmount(date(2026, 1, 1), Decimal(100_000)),
    DatedAmount(date(2026, 6, 1), Decimal(120_000)),
]


@pytest.mark.parametrize(
    ("on", "expected"),
    [
        (date(2025, 12, 31), None),  # aucun montant en vigueur : rien n'est deviné
        (date(2026, 1, 1), Decimal(100_000)),
        (date(2026, 5, 31), Decimal(100_000)),
        (date(2026, 6, 1), Decimal(120_000)),  # RG-15 : le montant en vigueur à la date
    ],
)
def test_amount_at(on: date, expected: Decimal | None) -> None:
    assert amount_at(AMOUNTS, on) == expected


@pytest.mark.parametrize(
    ("events", "expected"),
    [
        ([], ACTIVE),
        (["suspended"], SUSPENDED),
        (["suspended", "resumed"], ACTIVE),
        (["stopped", "resumed"], STOPPED),  # un arrêt est définitif
        (["renewal_no"], STOPPED),
        (["renewal_yes"], ACTIVE),
    ],
)
def test_status(events: list[str], expected: CommitmentStatus) -> None:
    assert status(events) is expected


@pytest.mark.parametrize(
    ("state", "done", "expected"),
    [
        (ACTIVE, set(), [date(2026, 10, 5), date(2026, 11, 5), date(2026, 12, 5)]),
        (ACTIVE, {date(2026, 10, 5), date(2026, 11, 5)}, [date(2026, 12, 5)]),
        (SUSPENDED, set(), []),
        (STOPPED, set(), []),
    ],
)
def test_to_generate(state: CommitmentStatus, done: set[date], expected: list[date]) -> None:
    # Aujourd'hui le 20/11, 15 jours d'avance : jusqu'au 05/12 ; la première, oubliée, aussi.
    got = to_generate(date(2026, 10, 5), Periodicity.MONTHLY, date(2026, 11, 20), 15, done, state)
    assert got == expected


@pytest.mark.parametrize(
    ("today", "answered", "state", "expected"),
    [
        (date(2026, 11, 30), False, ACTIVE, False),  # trop tôt
        (date(2026, 12, 1), False, ACTIVE, True),  # 30 jours avant le 31/12
        (date(2026, 12, 31), False, SUSPENDED, True),
        (date(2026, 12, 15), True, ACTIVE, False),  # déjà répondu
        (date(2027, 1, 1), False, ACTIVE, False),  # date limite passée
        (date(2026, 12, 15), False, STOPPED, False),
    ],
)
def test_renewal_question(
    today: date, answered: bool, state: CommitmentStatus, expected: bool
) -> None:
    assert renewal_question_due(date(2026, 12, 31), 30, today, answered, state) is expected


def test_no_question_without_a_termination_deadline() -> None:
    assert renewal_question_due(None, 30, date(2026, 12, 15), False, ACTIVE) is False


def test_the_deadline_repeats_each_period() -> None:
    first = date(2026, 1, 31)
    yearly = Periodicity.YEARLY
    assert pending_deadline(first, yearly, 30, date(2026, 1, 10), set(), ACTIVE) == first
    # Oui en 2026 : la question revient avant la date limite de 2027.
    assert pending_deadline(first, yearly, 30, date(2026, 6, 1), {first}, ACTIVE) is None
    later = date(2027, 1, 15)
    assert pending_deadline(first, yearly, 30, later, {first}, ACTIVE) == date(2027, 1, 31)
