"""Engagements récurrents (SPEC §6.D) : tout ce qui revient ou a une échéance.

Ajout seul partout : un engagement ne se modifie pas ; un nouveau montant s'ajoute avec sa date
d'effet (RG-15) ; suspension, reprise, arrêt et réponses à « Toujours utile ? » sont des
événements avec leur pourquoi ; chaque échéance générée garde le lien vers sa dépense.
Les salaires n'y figurent pas (paie, lot 5) : une dépense générée serait visible du responsable
du pôle.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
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
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.expenses.models import Expense, ExpenseCategory
from jini.identity.models import User
from jini.organisation.models import Department

KINDS = (
    "rent",
    "insurance",
    "telecom",
    "software",
    "hosting",
    "domain",
    "service_contract",
    "equipment_rental",
    "membership",
    "other",
)


class Commitment(Base):
    __tablename__ = "commitments"
    __table_args__ = (
        CheckConstraint(f"kind IN {KINDS}", name="kind_known"),
        CheckConstraint(
            "periodicity IN ('monthly', 'quarterly', 'yearly')", name="periodicity_known"
        ),
        CheckConstraint("char_length(name) BETWEEN 3 AND 120", name="name_length"),
        CheckConstraint("char_length(rationale) BETWEEN 3 AND 500", name="rationale_length"),
        CheckConstraint("reminder_days BETWEEN 1 AND 365", name="reminder_days_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(32))
    referent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Department.id))
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(ExpenseCategory.id))
    rationale: Mapped[str] = mapped_column(Text)
    periodicity: Mapped[str] = mapped_column(String(16))
    first_due_on: Mapped[date] = mapped_column(Date)
    auto_renew: Mapped[bool] = mapped_column(Boolean)
    # Date limite de résiliation de la période en cours ; les suivantes suivent la périodicité.
    termination_deadline: Mapped[date | None] = mapped_column(Date)
    reminder_days: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CommitmentAmount(Base):
    """Montant daté (RG-15) : une échéance prend le montant en vigueur à sa date."""

    __tablename__ = "commitment_amounts"
    __table_args__ = (
        CheckConstraint("currency IN ('XAF', 'EUR')", name="currency_known"),
        CheckConstraint("amount_original > 0 AND amount_xaf > 0", name="amounts_positive"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    commitment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Commitment.id), index=True)
    amount_original: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    currency: Mapped[str] = mapped_column(String(3))
    amount_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    valid_from: Mapped[date] = mapped_column(Date)
    rationale: Mapped[str] = mapped_column(Text)
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CommitmentEvent(Base):
    __tablename__ = "commitment_events"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('suspended', 'resumed', 'stopped', 'renewal_yes', 'renewal_no')",
            name="kind_known",
        ),
        CheckConstraint("kind = 'renewal_yes' OR char_length(reason) >= 3", name="reason_required"),
        CheckConstraint(
            "(kind IN ('renewal_yes', 'renewal_no')) = (deadline IS NOT NULL)",
            name="deadline_for_renewal",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    commitment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Commitment.id), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    # Réponse à « Toujours utile ? » : la date limite de résiliation concernée.
    deadline: Mapped[date | None] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CommitmentOccurrence(Base):
    """Échéance générée : la dépense `to_pay` créée pour elle (circuit 5.3)."""

    __tablename__ = "commitment_occurrences"
    __table_args__ = (UniqueConstraint("commitment_id", "due_on"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    commitment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Commitment.id))
    due_on: Mapped[date] = mapped_column(Date)
    expense_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Expense.id), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CommitmentReminder(Base):
    """« Toujours utile ? » envoyé au référent, une fois par date limite."""

    __tablename__ = "commitment_reminders"
    __table_args__ = (UniqueConstraint("commitment_id", "deadline"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    commitment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Commitment.id))
    deadline: Mapped[date] = mapped_column(Date)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
