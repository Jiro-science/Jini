"""Patrimoine (SPEC §6.E, §8) : fiches de biens, historique des états et des attributaires,
photos et justificatifs, confirmation d'un don déclaré. Tout est en ajout seul : l'état et
l'attributaire en vigueur sont les derniers inscrits."""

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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.capital.models import CapitalMovement
from jini.db.base import Base
from jini.expenses.models import Expense
from jini.files.models import StoredFile
from jini.identity.models import User
from jini.organisation.models import Department


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (
        CheckConstraint(
            "origin IN ('purchase', 'donation', 'in_kind_contribution')", name="origin_known"
        ),
        CheckConstraint("(origin = 'purchase') = (expense_id IS NOT NULL)", name="purchase_linked"),
        CheckConstraint(
            "(origin = 'in_kind_contribution') = (capital_movement_id IS NOT NULL)",
            name="in_kind_linked",
        ),
        CheckConstraint("value_xaf >= 0", name="value_positive"),
        CheckConstraint("char_length(name) BETWEEN 2 AND 120", name="name_length"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(60))
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Department.id), index=True)
    origin: Mapped[str] = mapped_column(String(32))
    # Valeur d'achat, estimée (don) ou d'apport, en XAF.
    value_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    acquired_on: Mapped[date] = mapped_column(Date)
    # Pourquoi de l'acquisition (§6.E).
    rationale: Mapped[str] = mapped_column(Text)
    expense_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Expense.id), unique=True)
    capital_movement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(CapitalMovement.id), unique=True
    )
    declared_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    declared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AssetState(Base):
    __tablename__ = "asset_states"
    __table_args__ = (
        CheckConstraint(
            "state IN ('new', 'good', 'needs_repair', 'out_of_service', 'sold')",
            name="state_known",
        ),
        CheckConstraint(
            "state NOT IN ('out_of_service', 'sold') OR char_length(reason) >= 3",
            name="reason_required",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Asset.id), index=True)
    state: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AssetAssignment(Base):
    """Personne attributaire (NULL : le bien n'est attribué à personne)."""

    __tablename__ = "asset_assignments"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Asset.id), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id), index=True)
    reason: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AssetFile(Base):
    __tablename__ = "asset_files"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Asset.id), index=True)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id))


class AssetConfirmation(Base):
    """Confirmation d'un don déclaré par une personne qui ne gère pas (mode « everyone »)."""

    __tablename__ = "asset_confirmations"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Asset.id), unique=True)
    confirmed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
