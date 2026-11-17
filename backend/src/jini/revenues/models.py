"""Recettes (SPEC §6.C) : saisie mensuelle par la finance, en ajout seul (« rien ne s'efface »).

Une erreur se corrige par une écriture liée (`corrects_id`) avec son pourquoi, jamais en
modifiant la ligne d'origine (RG-03).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.files.models import StoredFile
from jini.identity.models import User


class Revenue(Base):
    __tablename__ = "revenues"
    __table_args__ = (
        CheckConstraint("currency IN ('XAF', 'EUR')", name="currency_known"),
        CheckConstraint("category IN ('sales', 'funding_round', 'other')", name="category_known"),
        CheckConstraint("amount_original <> 0 AND amount_xaf <> 0", name="amount_not_zero"),
        CheckConstraint("extract(day from period) = 1", name="period_is_month"),
        CheckConstraint("char_length(description) BETWEEN 3 AND 500", name="description_length"),
        # Une correction peut être négative et dit toujours ce qu'elle corrige.
        CheckConstraint(
            "corrects_id IS NOT NULL OR (amount_original > 0 AND amount_xaf > 0)",
            name="positive_unless_correction",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    # Premier jour du mois concerné.
    period: Mapped[date] = mapped_column(Date, index=True)
    category: Mapped[str] = mapped_column(String(16))
    amount_original: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    currency: Mapped[str] = mapped_column(String(3))
    amount_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    description: Mapped[str] = mapped_column(Text)
    file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(StoredFile.id))
    corrects_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jini.revenues.id"))
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
