"""Dividendes : réserve légale, distribuable, répartition exacte (tableaux de cas, D24)."""

import uuid
from decimal import Decimal

import pytest

from jini.policies.dividends import (
    Holding,
    Proposal,
    Recorded,
    Statutes,
    check,
    may_correct,
    may_record,
    minimum_reserve,
    missing,
    nearest_exact,
    split,
    weights,
    with_corrections,
)

A, B, C = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
HOLDINGS = [
    Holding(A, 600, Decimal(6_000_000)),
    Holding(B, 300, Decimal(1_000_000)),
    Holding(C, 100, Decimal(0)),
]
STATUTES = Statutes(Decimal(10), Decimal(20), "pro_rata_shares")


def _proposal(**changes: Decimal) -> Proposal:
    base = {
        "profit_xaf": Decimal(10_000_000),
        "retained_xaf": Decimal(0),
        "share_capital_xaf": Decimal(10_000_000),
        "reserve_before_xaf": Decimal(0),
        "reserve_allocation_xaf": Decimal(1_000_000),
        "amount_xaf": Decimal(9_000_000),
    }
    return Proposal(**{**base, **changes})


def test_missing_statutory_parameters_block_everything() -> None:
    blank = Statutes(None, None, None)
    assert missing(blank) == ["legal_reserve_rate", "legal_reserve_cap", "dividend_rule"]
    assert not check(_proposal(), blank, HOLDINGS).allowed
    assert not check(_proposal(), Statutes(Decimal(10), None, "pro_rata_shares"), HOLDINGS).allowed
    assert not check(_proposal(), Statutes(Decimal(10), Decimal(20), None), HOLDINGS).allowed


@pytest.mark.parametrize(
    ("changes", "minimum"),
    [
        ({}, Decimal(1_000_000)),  # 10 % du bénéfice
        ({"reserve_before_xaf": Decimal(1_500_000)}, Decimal(500_000)),  # plafond 2 000 000
        ({"reserve_before_xaf": Decimal(2_000_000)}, Decimal(0)),  # plafond atteint
        ({"profit_xaf": Decimal(-5)}, Decimal(0)),  # perte : rien à doter
    ],
)
def test_minimum_reserve(changes: dict[str, Decimal], minimum: Decimal) -> None:
    assert minimum_reserve(_proposal(**changes), Decimal(10), Decimal(20)) == minimum


@pytest.mark.parametrize(
    ("changes", "allowed"),
    [
        ({}, True),
        ({"reserve_allocation_xaf": Decimal(999_999)}, False),  # sous le minimum légal
        ({"reserve_allocation_xaf": Decimal(2_000_001), "amount_xaf": Decimal(1_000)}, False),
        ({"amount_xaf": Decimal(9_000_001)}, False),  # au-delà du distribuable
        ({"amount_xaf": Decimal(9_500_000), "retained_xaf": Decimal(500_000)}, True),
        ({"amount_xaf": Decimal(0)}, False),
        ({"amount_xaf": Decimal(1_001)}, False),  # 1 001 x 600 / 1 000 : pas au franc près
    ],
)
def test_check(changes: dict[str, Decimal], allowed: bool) -> None:
    decision = check(_proposal(**changes), STATUTES, HOLDINGS)
    assert decision.allowed is allowed
    if not allowed:
        assert decision.reason


def test_rule_is_a_parameter_not_a_fixed_design() -> None:
    by_shares = weights("pro_rata_shares", HOLDINGS)
    by_paid = weights("pro_rata_paid_capital", HOLDINGS)
    assert by_shares == {A: 600, B: 300, C: 100}
    assert by_paid == {A: 6_000_000, B: 1_000_000}  # rien de libéré : aucune part
    assert split(Decimal(1_000_000), by_shares) == {
        A: Decimal(600_000),
        B: Decimal(300_000),
        C: Decimal(100_000),
    }
    assert split(Decimal(7_000_000), by_paid) == {A: Decimal(6_000_000), B: Decimal(1_000_000)}


def test_inexact_split_is_signalled_with_the_nearest_exact_amount() -> None:
    shares = weights("pro_rata_shares", HOLDINGS)
    assert split(Decimal(1_001), shares) is None
    assert nearest_exact(Decimal(1_001), shares) == Decimal(1_000)
    assert nearest_exact(Decimal(5), shares) is None


D1, D2, X, Y = (uuid.uuid4() for _ in range(4))


@pytest.mark.parametrize(
    ("status", "allowed"),
    [
        ("proposed", False),
        ("validated", False),
        ("suspended", False),
        ("effective", False),
        ("rejected", True),
        ("cancelled", True),
    ],
)
def test_one_distribution_per_decision_and_year(status: str, allowed: bool) -> None:
    known = [Recorded(X, D1, 2026, status)]
    assert may_record(D1, 2026, known).allowed is allowed
    assert may_record(D1, 2025, known).allowed
    assert may_record(D2, 2026, known).allowed


def test_a_mistake_is_corrected_by_a_linked_distribution() -> None:
    wrong = Recorded(X, D1, 2026, "effective")
    assert may_record(D1, 2026, [wrong], X).allowed
    # Avant l'effet, un refus ou une opposition suffit ; une inconnue ne se corrige pas.
    assert not may_record(D1, 2026, [Recorded(X, D1, 2026, "validated")], X).allowed
    assert not may_record(D1, 2026, [wrong], Y).allowed
    # Une correction à la fois ; refusée, elle laisse la place à une autre.
    assert not may_record(D1, 2026, [wrong, Recorded(Y, D1, 2026, "proposed", X)], X).allowed
    assert may_record(D1, 2026, [wrong, Recorded(Y, D1, 2026, "rejected", X)], X).allowed


def test_an_effective_correction_replaces_the_first() -> None:
    known = [Recorded(X, D1, 2026, "effective"), Recorded(Y, D1, 2026, "effective", X)]
    assert [r.status for r in with_corrections(known)] == ["corrected", "effective"]
    # On corrige ensuite la correction, jamais la première ; et pas de seconde distribution.
    assert not may_correct(X, known).allowed
    assert may_correct(Y, known).allowed
    assert not may_record(D1, 2026, known).allowed
    # Avant l'effet de la correction, la première compte encore.
    pending = [known[0], Recorded(Y, D1, 2026, "validated", X)]
    assert with_corrections(pending)[0].status == "effective"
