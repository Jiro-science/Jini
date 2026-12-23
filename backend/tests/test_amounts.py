"""Convention des montants : aucune colonne en virgule flottante dans les modèles."""

from decimal import Decimal

import pytest
from sqlalchemy import Float, Numeric

from jini.capital.amounts import AmountTooSmallError, Currency, to_xaf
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
    ("amount", "currency"), [("0.4", Currency.XAF), ("-0.49", Currency.XAF), ("0.0007", "EUR")]
)
def test_an_amount_worth_no_franc_is_refused(amount: str, currency: str) -> None:
    with pytest.raises(AmountTooSmallError):
        to_xaf(Decimal(amount), Currency(currency))


def test_small_amounts_round_to_the_franc() -> None:
    assert to_xaf(Decimal("0.5"), Currency.XAF) == 1
    assert to_xaf(Decimal("0.01"), Currency.EUR) == 7
    assert to_xaf(Decimal(0), Currency.XAF) == 0
