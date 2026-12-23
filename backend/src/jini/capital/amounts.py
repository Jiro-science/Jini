"""Montants (CLAUDE.md règle 5, RG-33) : Decimal uniquement ; montant d'origine conservé, montant
en XAF calculé ; l'EUR au taux fixe de 655,957 XAF ; le franc CFA n'a pas de subdivision."""

from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

EUR_TO_XAF = Decimal("655.957")


class Currency(StrEnum):
    XAF = "XAF"
    EUR = "EUR"


class AmountTooSmallError(ValueError):
    """Montant saisi qui vaut zéro franc une fois arrondi : 0,4 XAF, par exemple."""


def to_xaf(amount: Decimal, currency: Currency) -> Decimal:
    rate = EUR_TO_XAF if currency is Currency.EUR else Decimal(1)
    rounded = (amount * rate).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    if rounded == 0 and amount != 0:
        raise AmountTooSmallError
    return rounded
