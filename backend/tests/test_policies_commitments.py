"""Engagements récurrents (SPEC §6.D, RG-15) : tableaux de cas (D24)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from jini.policies.commitments import (
    CommitmentStatus,
    DatedAmount,
    Periodicity,
    amount_at,
    is_outdated,
    occurrences,
    pending_deadline,
    recording_time,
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


T0 = datetime(2026, 1, 1, 9, tzinfo=UTC)


def _dated(month: int, amount: int, order: int) -> DatedAmount:
    """Montant qui vaut dès le 1er du mois, enregistré en `order`-ième."""
    return DatedAmount(date(2026, month, 1), Decimal(amount), T0 + timedelta(days=order))


AMOUNTS = [_dated(1, 100_000, 1), _dated(6, 120_000, 2)]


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
    ("amounts", "on", "expected"),
    [
        # Même date de début : le dernier enregistré gagne (#213).
        ([_dated(1, 300, 1), _dated(1, 350, 2)], date(2026, 1, 1), 350),
        # Plusieurs corrections de suite, même en revenant au premier montant.
        ([_dated(1, 300, 1), _dated(1, 350, 2), _dated(1, 300, 3)], date(2026, 2, 1), 300),
        # Dates différentes : la date de début compte d'abord, jamais l'ordre de saisie.
        ([_dated(6, 400, 1), _dated(1, 350, 2)], date(2026, 6, 1), 400),
        ([_dated(6, 400, 1), _dated(1, 350, 2)], date(2026, 5, 31), 350),
        # Corriger le premier ne touche pas le suivant.
        ([_dated(1, 300, 1), _dated(6, 400, 2), _dated(1, 350, 3)], date(2026, 7, 1), 400),
    ],
)
def test_the_last_recorded_amount_wins(amounts: list[DatedAmount], on: date, expected: int) -> None:
    assert amount_at(amounts, on) == expected
    assert amount_at(amounts[::-1], on) == expected  # quel que soit l'ordre de lecture


def test_a_new_amount_is_always_recorded_after_the_last_one() -> None:
    assert recording_time(T0, None) == T0
    assert recording_time(T0 + timedelta(hours=1), T0) == T0 + timedelta(hours=1)
    assert recording_time(T0, T0) > T0  # même instant
    assert recording_time(T0 - timedelta(hours=1), T0) > T0  # horloge recalée


@pytest.mark.parametrize(
    ("charged", "due", "closed", "expected"),
    [
        (100_000, date(2026, 5, 1), False, False),
        (100_000, date(2026, 6, 1), False, True),
        (100_000, date(2026, 6, 1), True, False),  # refusée ou annulée : déjà corrigée
        (100_000, date(2025, 12, 1), False, False),  # aucun montant en vigueur : rien à comparer
    ],
)
def test_outdated_expense(charged: int, due: date, closed: bool, expected: bool) -> None:
    assert is_outdated(Decimal(charged), AMOUNTS, due, closed) is expected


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
