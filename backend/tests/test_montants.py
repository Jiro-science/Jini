"""Convention des montants : aucune colonne en virgule flottante dans les modèles."""

from sqlalchemy import Float, Numeric

from jini.db.models import Base


def test_aucune_colonne_en_virgule_flottante() -> None:
    flottantes = [
        f"{table.name}.{colonne.name}"
        for table in Base.metadata.tables.values()
        for colonne in table.columns
        if isinstance(colonne.type, Float)
        or (isinstance(colonne.type, Numeric) and not colonne.type.asdecimal)
    ]

    assert flottantes == []
