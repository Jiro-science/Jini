"""Avis du rapport mensuel : envoyé une fois par mois (le 1er), en ajout seul."""

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base


class MonthlyReportNotice(Base):
    __tablename__ = "monthly_report_notices"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    # Mois du rapport annoncé (le mois écoulé), une seule fois.
    month: Mapped[date] = mapped_column(Date, unique=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
