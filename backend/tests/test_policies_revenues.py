"""Correction d'une recette (RG-45) : jamais sous zéro."""

from decimal import Decimal

import pytest

from jini.policies.revenues import may_correct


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
