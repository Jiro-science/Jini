"""Convention des montants : aucune colonne en virgule flottante dans les modèles."""

from decimal import Decimal

import pytest
from sqlalchemy import Float, Numeric

from jini.capital.amounts import AmountTooSmallError, CentimesError, Currency, to_xaf
from jini.db.models import Base


def test_no_floating_point_column() -> None:
    float_columns = [
        f"{table.name}.{column.name}"
        for table in Base.metadata.tables.values()
        for column in table.columns
        if isinstance(column.type, Float)
        or (isinstance(column.type, Numeric) and not column.type.asdecimal)
    ]

    assert float_columns == []


@pytest.mark.parametrize(
    ("amount", "currency", "refusal"),
    [
        # Le franc CFA n'a pas de centimes (RG-58).
        ("0.4", "XAF", CentimesError),
        ("-0.49", "XAF", CentimesError),
        ("0.5", "XAF", CentimesError),
        ("10.55", "XAF", CentimesError),
        ("0.0007", "EUR", AmountTooSmallError),
    ],
)
def test_an_amount_worth_no_franc_is_refused(
    amount: str, currency: str, refusal: type[ValueError]
) -> None:
    with pytest.raises(refusal):
        to_xaf(Decimal(amount), Currency(currency))


def test_small_amounts_round_to_the_franc() -> None:
    assert to_xaf(Decimal("1.00"), Currency.XAF) == 1
    assert to_xaf(Decimal("0.01"), Currency.EUR) == 7
    assert to_xaf(Decimal(0), Currency.XAF) == 0
