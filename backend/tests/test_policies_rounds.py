"""Levées et prix de référence (RG-07, RG-08) : tableaux de cas (D24)."""

from decimal import Decimal

import pytest

from jini.policies.rounds import Round, may_link, price_for

ALL_ONLY = Round(Decimal(10_000))
WITH_FOUNDER = Round(Decimal(10_000), Decimal(5_000))


@pytest.mark.parametrize(
    ("round_", "kind", "expected"),
    [
        (ALL_ONLY, "founder", Decimal(10_000)),  # sans prix de catégorie : « tous »
        (ALL_ONLY, "external_shareholder", Decimal(10_000)),
        (WITH_FOUNDER, "founder", Decimal(5_000)),  # le prix fondateur prévaut
        (WITH_FOUNDER, "external_shareholder", Decimal(10_000)),
    ],
)
def test_price_for(round_: Round, kind: str, expected: Decimal) -> None:
    assert price_for(round_, kind) == expected


@pytest.mark.parametrize(
    ("kind", "movement", "price", "allowed"),
    [
        ("founder", "subscription", Decimal(5_000), True),
        ("founder", "subscription", Decimal(10_000), False),  # pas le prix applicable
        ("external_shareholder", "subscription", Decimal(10_000), True),
        ("external_shareholder", "subscription", None, False),
        ("external_shareholder", "capital_payment", Decimal(10_000), False),
    ],
)
def test_may_link(kind: str, movement: str, price: Decimal | None, allowed: bool) -> None:
    decision = may_link(WITH_FOUNDER, kind, movement, price)
    assert decision.allowed is allowed
    if not allowed:
        assert decision.reason
