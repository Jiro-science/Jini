"""Levées et prix de référence (SPEC §6.B, RG-07, RG-08).

- Une levée fixe son prix par une décision effective du registre des décisions.
- RG-08 : sans prix de catégorie, le prix « tous » s'applique ; un prix `founder` prévaut pour
  les fondateurs.
- RG-07 : le prix est copié dans le mouvement ; une souscription rattachée à une levée doit porter
  exactement le prix applicable à l'actionnaire (jamais recalculé ensuite).
Interface pure ; tests/test_policies_rounds.py en est la spécification.
"""

from dataclasses import dataclass
from decimal import Decimal

from jini.policies.common import PolicyDecision, allow, block


@dataclass(frozen=True)
class Round:
    reference_price: Decimal
    founder_price: Decimal | None = None


def price_for(round_: Round, shareholder_kind: str) -> Decimal:
    if shareholder_kind == "founder" and round_.founder_price is not None:
        return round_.founder_price
    return round_.reference_price


def may_link(
    round_: Round, shareholder_kind: str, movement_type: str, unit_price: Decimal | None
) -> PolicyDecision:
    """Rattacher un mouvement à une levée : une souscription au prix applicable seulement."""
    if movement_type != "subscription":
        return block("Seule une souscription se rattache à une levée")
    expected = price_for(round_, shareholder_kind)
    if unit_price is None or unit_price != expected:
        return block(f"Prix unitaire attendu pour cette levée : {expected}")
    return allow()
