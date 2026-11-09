"""Types de colonnes partagés.

Convention (CLAUDE.md, règle métier n°5) : tout montant est un NUMERIC exact, jamais un float.
Chaque montant est stocké avec sa devise d'origine et son équivalent en XAF.
"""

from decimal import Decimal

from sqlalchemy import Numeric

# 18 chiffres dont 2 décimales : couvre les montants XAF (sans décimales) et EUR (centimes).
AMOUNT_PRECISION = 18
AMOUNT_SCALE = 2


def Amount() -> Numeric[Decimal]:  # noqa: N802 (se lit comme un type de colonne)
    """Type de colonne pour un montant : NUMERIC exact, converti en Decimal côté Python."""
    return Numeric(precision=AMOUNT_PRECISION, scale=AMOUNT_SCALE, asdecimal=True)
