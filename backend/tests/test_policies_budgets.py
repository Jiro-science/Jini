"""Budgets mensuels par pôle : niveau d'alerte (tableau de cas, D24)."""

from decimal import Decimal

import pytest

from jini.policies.budgets import BudgetLevel, level


@pytest.mark.parametrize(
    ("spent", "budget", "expected"),
    [
        (Decimal(500), None, BudgetLevel.NONE),  # sans budget : aucune alerte
        (Decimal(0), Decimal(1000), BudgetLevel.OK),
        (Decimal(799), Decimal(1000), BudgetLevel.OK),
        (Decimal(800), Decimal(1000), BudgetLevel.WARNING),  # 80 % atteints
        (Decimal(1000), Decimal(1000), BudgetLevel.WARNING),  # au budget, pas au-delà
        (Decimal(1001), Decimal(1000), BudgetLevel.OVER),
        (Decimal(0), Decimal(0), BudgetLevel.OK),  # rien de dépensé : rien à signaler
        (Decimal(1), Decimal(0), BudgetLevel.OVER),  # budget nul : toute dépense dépasse
    ],
)
def test_level(spent: Decimal, budget: Decimal | None, expected: BudgetLevel) -> None:
    assert level(spent, budget) is expected
