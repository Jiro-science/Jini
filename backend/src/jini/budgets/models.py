"""Budgets mensuels par pôle, en ajout seul : le dernier budget saisi pour un pôle et un mois
fait foi ; les précédents restent, avec leur pourquoi."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.identity.models import User
from jini.organisation.models import Department


class DepartmentBudget(Base):
    __tablename__ = "department_budgets"
    __table_args__ = (
        CheckConstraint("amount_xaf >= 0", name="amount_not_negative"),
        CheckConstraint("extract(day from month) = 1", name="month_first_day"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Department.id), index=True)
    # Premier jour du mois.
    month: Mapped[date] = mapped_column(Date)
    amount_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    rationale: Mapped[str] = mapped_column(Text)
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Ordre de saisie donné par la base : le dernier saisi fait foi, même au même instant.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)


class BudgetAlert(Base):
    """Alerte envoyée une fois par pôle, mois et niveau (80 %, dépassement)."""

    __tablename__ = "budget_alerts"
    __table_args__ = (
        UniqueConstraint("department_id", "month", "level"),
        CheckConstraint("level IN ('warning', 'over')", name="level_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Department.id))
    month: Mapped[date] = mapped_column(Date)
    level: Mapped[str] = mapped_column(String(16))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
