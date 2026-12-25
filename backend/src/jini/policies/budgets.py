"""Budgets mensuels par pôle (SPEC §6.C, porteur 17/11/2026) : niveau d'alerte.

Le réel compte les dépenses approuvées du mois (date de la dépense), l'engagé les demandes
accordées et pas encore dépensées (RG-64). Alerte à 80 % du budget, réel et engagé ensemble,
puis au dépassement ; sans budget, aucune alerte (jamais de budget deviné). Rien de dépensé :
jamais d'alerte, même avec un budget de zéro.
Interface pure ; tests/test_policies_budgets.py en est la spécification.
"""

from decimal import Decimal
from enum import StrEnum

WARNING_RATIO = Decimal("0.8")


class BudgetLevel(StrEnum):
    NONE = "none"  # pas de budget fixé
    OK = "ok"
    WARNING = "warning"  # 80 % atteints
    OVER = "over"  # dépassé


def level(spent: Decimal, budget: Decimal | None) -> BudgetLevel:
    if budget is None:
        return BudgetLevel.NONE
    if spent > budget:
        return BudgetLevel.OVER
    if spent > 0 and spent >= budget * WARNING_RATIO:
        return BudgetLevel.WARNING
    return BudgetLevel.OK
