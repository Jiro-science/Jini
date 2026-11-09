"""Convention des montants : aucune colonne en virgule flottante dans les modèles."""

from sqlalchemy import Float, Numeric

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
