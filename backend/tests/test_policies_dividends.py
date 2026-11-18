"""Dividendes : réserve légale, distribuable, répartition exacte (tableaux de cas, D24)."""

import uuid
from decimal import Decimal

import pytest

from jini.policies.dividends import (
    Holding,
    Proposal,
    Statutes,
    check,
    minimum_reserve,
    missing,
    nearest_exact,
    split,
    weights,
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
