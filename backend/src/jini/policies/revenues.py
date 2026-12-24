"""Correction d'une recette (SPEC §6.C, RG-03, RG-45, RG-48).

Une recette et toutes ses corrections ne descendent jamais sous zéro ; une correction à la hausse
reste permise. Une correction garde la catégorie d'origine : pour en changer, on corrige jusqu'à
zéro, puis on saisit une nouvelle recette. Interface pure ;
tests/test_policies_revenues.py en est la spécification.
"""

from decimal import Decimal

from jini.policies.amounts import xaf
from jini.policies.common import PolicyDecision, allow, block


def may_categorize(origin: str, chosen: str) -> PolicyDecision:
    """`origin` : la catégorie de la recette d'origine, même pour une correction de correction."""
    if chosen == origin:
        return allow()
    return block(
        "Une correction garde la catégorie d'origine. Pour en changer, corrigez la recette "
        "jusqu'à zéro, puis saisissez-la dans la bonne catégorie."
    )


def may_correct(remaining_xaf: Decimal, difference_xaf: Decimal) -> PolicyDecision:
    """`remaining_xaf` : la recette d'origine plus ses corrections déjà inscrites."""
    if difference_xaf >= 0 or remaining_xaf + difference_xaf >= 0:
        return allow()
    left = xaf(int(max(remaining_xaf, Decimal(0))))
    return block(
        f"La correction ne peut pas dépasser le montant restant de la recette ({left} XAF)."
    )
