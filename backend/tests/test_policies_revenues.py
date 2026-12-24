"""Correction d'une recette : jamais sous zéro (RG-45), même catégorie (RG-48)."""

from decimal import Decimal

import pytest

from jini.policies.revenues import may_categorize, may_correct


@pytest.mark.parametrize(
    ("origin", "chosen", "allowed"),
    [
        ("sales", "sales", True),
        ("sales", "other", False),
        ("sales", "funding_round", False),
        ("other", "sales", False),
        ("other", "other", True),
    ],
)
def test_a_correction_keeps_the_category(origin: str, chosen: str, allowed: bool) -> None:
    assert may_categorize(origin, chosen).allowed is allowed


@pytest.mark.parametrize(
    ("remaining", "difference", "allowed"),
    [
        (65956, -1, True),
        (65956, -65956, True),  # à zéro pile
        (65956, -65957, False),
        (65956, -999999, False),
        (0, -1, False),
        (0, 1, True),  # à la hausse, toujours
        (65956, 500000, True),
        (-934043, 1, True),  # recette déjà négative, inscrite avant la règle : on la remonte
        (-934043, -1, False),
    ],
)
def test_a_revenue_never_goes_below_zero(remaining: int, difference: int, allowed: bool) -> None:
    assert may_correct(Decimal(remaining), Decimal(difference)).allowed is allowed


def test_the_refusal_says_what_is_left() -> None:
    reason = may_correct(Decimal(65956), Decimal(-999999)).reason
    assert reason is not None
    assert "65 956 XAF" in reason
