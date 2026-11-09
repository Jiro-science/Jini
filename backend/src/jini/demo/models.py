"""Table de démonstration : identifiant UUID, montant NUMERIC et devise, horodatage UTC."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.db.types import Amount


class DemoNote(Base):
    __tablename__ = "demo_notes"
    __table_args__ = (CheckConstraint("currency IN ('XAF', 'EUR')", name="currency_allowed"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    label: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(Amount())
    currency: Mapped[str] = mapped_column(String(3))
    amount_xaf: Mapped[Decimal] = mapped_column(Amount())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
