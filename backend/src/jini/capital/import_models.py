"""Import du classeur réel : paramètres choisis et sort de chaque ligne, en ajout seul.

Les chiffres absents du classeur (valeur d'une action, prix par phase, nature des charges fixes,
date des apports) et le sort de chaque excédent sont des choix humains : ils sont gardés avec
leur auteur, leur date et leur pourquoi. Les promesses (Feuil3) et les prêts (Feuil4) restent ici,
hors du registre, en attendant une augmentation de capital et le module des prêts.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jini.capital.models import Shareholder
from jini.db.base import Base
from jini.files.models import StoredFile
from jini.identity.models import User


class CapitalImport(Base):
    __tablename__ = "capital_imports"
    __table_args__ = (
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
        CheckConstraint("share_value IS NULL OR share_value > 0", name="share_value_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id))
    # Empreinte du contenu lu (pas des octets) : le même classeur ne s'importe pas deux fois.
    content_sha256: Mapped[str] = mapped_column(String(64), unique=True)
    share_value: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    # Libellé de colonne de phase → prix (texte décimal exact).
    phase_prices: Mapped[dict[str, Any]] = mapped_column(JSONB)
    charges_nature: Mapped[str | None] = mapped_column(String(32))
    charges_rationale: Mapped[str | None] = mapped_column(Text)
    occurred_on: Mapped[date | None] = mapped_column(Date)
    rationale: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CapitalImportLine(Base):
    __tablename__ = "capital_import_lines"
    __table_args__ = (
        UniqueConstraint("import_id", "sheet", "row"),
        CheckConstraint(
            "kind IN ('capital_contributions', 'fixed_charges', 'investment_promises', "
            "'company_loans')",
            name="kind_known",
        ),
        # Une personne connue : son identifiant seulement ; inconnue : son libellé.
        CheckConstraint("(shareholder_id IS NULL) <> (label IS NULL)", name="who_once"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    import_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(CapitalImport.id), index=True)
    sheet: Mapped[str] = mapped_column(String(80))
    row: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(32))
    shareholder_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Shareholder.id))
    label: Mapped[str | None] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    excess: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    # Sort de l'excédent (Feuil1) ou nature des versements (Feuil2).
    choice: Mapped[str | None] = mapped_column(String(32))
    choice_rationale: Mapped[str | None] = mapped_column(Text)
    # Feuil3 : libellé de phase → actions promises.
    promised: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Mouvements proposés au registre pour cette ligne (identifiants).
    movement_ids: Mapped[list[Any] | None] = mapped_column(JSONB)
