"""Correction d'une dépense payée (SPEC §5.3, ADR-0055) : tableaux de cas (D24)."""

import uuid
from decimal import Decimal

import pytest

from jini.policies.expense_corrections import (
    Correction,
    CorrectionStatus,
    corrected_amount,
    difference,
    may_decide,
    may_propose,
    status,
)

AUTHOR, FINANCE, OTHER_FINANCE, PRESIDENT, STRANGER = (uuid.uuid4() for _ in range(5))
TEAM = frozenset({FINANCE, OTHER_FINANCE})
PRESIDENTS = frozenset({PRESIDENT})
UP = Decimal(50)


@pytest.mark.parametrize(
    ("actor", "author", "settled", "previous", "allowed"),
    [
        (FINANCE, AUTHOR, "paid", [], True),
        (FINANCE, AUTHOR, None, [], False),  # pas payée : refuser ou annuler
        (FINANCE, AUTHOR, "cancelled", [], False),
        (PRESIDENT, AUTHOR, "paid", [], False),  # il valide, il ne propose pas
        (AUTHOR, AUTHOR, "paid", [], False),
        (FINANCE, FINANCE, "paid", [], False),  # jamais sa propre dépense
        (OTHER_FINANCE, FINANCE, "paid", [], True),
        (FINANCE, AUTHOR, "paid", [Correction(FINANCE, UP)], False),  # une à la fois
        (FINANCE, AUTHOR, "paid", [Correction(FINANCE, UP, "approved")], True),
        (FINANCE, AUTHOR, "paid", [Correction(FINANCE, UP, "rejected")], True),
    ],
)
def test_who_proposes(
    actor: uuid.UUID,
    author: uuid.UUID,
    settled: str | None,
    previous: list[Correction],
    allowed: bool,
) -> None:
    assert may_propose(actor, author, TEAM, settled, previous).allowed is allowed


@pytest.mark.parametrize(
    ("actor", "author", "proposer", "decided", "presidents", "allowed", "state"),
    [
        (PRESIDENT, AUTHOR, FINANCE, None, PRESIDENTS, True, "proposed"),
        (FINANCE, AUTHOR, FINANCE, None, PRESIDENTS, False, "proposed"),
        (OTHER_FINANCE, AUTHOR, FINANCE, None, PRESIDENTS, False, "proposed"),
        (STRANGER, AUTHOR, FINANCE, None, PRESIDENTS, False, "proposed"),
        (PRESIDENT, PRESIDENT, FINANCE, None, PRESIDENTS, False, "blocked"),  # sa dépense
        (PRESIDENT, AUTHOR, PRESIDENT, None, PRESIDENTS, False, "blocked"),  # sa proposition
        (PRESIDENT, AUTHOR, FINANCE, None, frozenset(), False, "blocked"),
        (PRESIDENT, AUTHOR, FINANCE, "approved", PRESIDENTS, False, "approved"),
        (PRESIDENT, AUTHOR, FINANCE, "rejected", PRESIDENTS, False, "rejected"),
    ],
)
def test_who_decides(
    actor: uuid.UUID,
    author: uuid.UUID,
    proposer: uuid.UUID,
    decided: str | None,
    presidents: frozenset[uuid.UUID],
    allowed: bool,
    state: str,
) -> None:
    correction = Correction(proposer, UP, decided)
    assert may_decide(actor, correction, author, presidents).allowed is allowed
    assert status(correction, author, presidents) is CorrectionStatus(state)


def test_only_approved_corrections_count() -> None:
    corrections = [
        Correction(FINANCE, Decimal(50), "approved"),
        Correction(FINANCE, Decimal(-20), "approved"),
        Correction(FINANCE, Decimal(900), "rejected"),
        Correction(FINANCE, Decimal(700)),
    ]
    assert corrected_amount(Decimal(300), corrections) == 330


@pytest.mark.parametrize(
    ("current", "exact", "expected"),
    [(300, 350, 50), (350, 300, -50), (300, 0, -300), (300, 300, None), (300, -1, None)],
)
def test_difference(current: int, exact: int, expected: int | None) -> None:
    assert difference(Decimal(current), Decimal(exact)) == expected
