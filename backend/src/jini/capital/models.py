"""Registre du capital (SPEC §6.B, §8.3) : actionnaires, mouvements et événements du circuit.

Tout est en ajout seul (« rien ne s'efface », RG-03) : le rôle applicatif n'a ni UPDATE ni
DELETE. Une erreur se corrige par un mouvement `correction` lié. Le statut d'un mouvement est
calculé à partir de ses événements (§5.1), jamais stocké.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.files.models import StoredFile
from jini.identity.models import User

KINDS = ("founder", "external_shareholder")
MOVEMENT_TYPES = (
    "subscription",
    "capital_payment",
    "share_transfer",
    "cash_contribution",
    "in_kind_contribution",
    "correction",
)
EVENT_KINDS = ("endorsed", "validated", "rejected", "opposed", "lifted", "cancelled", "effective")
MAX_REASON = 500


class Shareholder(Base):
    """Actionnaire : un compte de Jini (D48 : identité dans person_profiles)."""

    __tablename__ = "shareholders"
    __table_args__ = (CheckConstraint(f"kind IN {KINDS}", name="kind_known"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), unique=True)
    # Détermine le prix de référence applicable (RG-08) ; peu mis en avant (§6.B).
    kind: Mapped[str] = mapped_column(String(32))
    registered_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CapitalMovement(Base):
    __tablename__ = "capital_movements"
    __table_args__ = (
        CheckConstraint(f"type IN {MOVEMENT_TYPES}", name="type_known"),
        CheckConstraint("currency IN ('XAF', 'EUR')", name="currency_known"),
        CheckConstraint("amount_original >= 0 AND amount_xaf >= 0", name="amounts_positive"),
        CheckConstraint("unit_price IS NULL OR unit_price >= 0", name="unit_price_positive"),
        # Seule une correction porte un nombre d'actions négatif ; une libération n'en porte pas.
        CheckConstraint(
            "(type = 'correction') OR (type = 'capital_payment' AND shares = 0) "
            "OR (type NOT IN ('correction', 'capital_payment') AND shares > 0)",
            name="shares_consistent",
        ),
        CheckConstraint(
            "(type = 'capital_payment') = (subscription_id IS NOT NULL)",
            name="payment_has_subscription",
        ),
        CheckConstraint(
            "(type = 'share_transfer') = (from_shareholder_id IS NOT NULL)",
            name="transfer_has_seller",
        ),
        CheckConstraint(
            "(type = 'correction') = (corrects_id IS NOT NULL)", name="correction_has_target"
        ),
        CheckConstraint("char_length(rationale) BETWEEN 3 AND 500", name="rationale_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    type: Mapped[str] = mapped_column(String(32))
    # Bénéficiaire (acquéreur pour une cession).
    shareholder_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Shareholder.id), index=True)
    from_shareholder_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Shareholder.id))
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jini.capital_movements.id")
    )
    corrects_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jini.capital_movements.id"))
    shares: Mapped[int] = mapped_column(BigInteger)
    share_class: Mapped[str | None] = mapped_column(String(32))
    # Levée de rattachement d'une souscription (prix copié, RG-07, RG-08) ; facultative.
    funding_round_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jini.funding_rounds.id", use_alter=True)
    )
    # Prix unitaire figé (RG-07), dans la devise d'origine.
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    currency: Mapped[str] = mapped_column(String(3))
    amount_original: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    amount_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    # Échéance de libération d'une souscription (D41, RG-34).
    due_date: Mapped[date | None] = mapped_column(Date)
    occurred_on: Mapped[date] = mapped_column(Date)
    rationale: Mapped[str] = mapped_column(Text)
    proposed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    proposed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CapitalMovementFile(Base):
    """Justificatif d'un mouvement (#21)."""

    __tablename__ = "capital_movement_files"
    __table_args__ = (UniqueConstraint("movement_id", "file_id"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    movement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(CapitalMovement.id), index=True)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id))


class CapitalMovementEvent(Base):
    """Validation, refus, opposition, effet : chacun inscrit aussi dans la chaîne « capital »."""

    __tablename__ = "capital_movement_events"
    __table_args__ = (
        CheckConstraint(f"kind IN {EVENT_KINDS}", name="kind_known"),
        CheckConstraint(
            "kind NOT IN ('rejected', 'opposed') OR char_length(reason) >= 3",
            name="reason_required",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    movement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(CapitalMovement.id), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    # Aucun auteur pour l'effet, constaté par le worker à la fin du délai.
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    reason: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CapitalLineVerification(Base):
    """« Je confirme cette ligne » : l'actionnaire concerné, une fois par mouvement (D20).
    Jamais de confirmation automatique : sans elle, la ligne reste « non vérifiée »."""

    __tablename__ = "capital_line_verifications"
    __table_args__ = (UniqueConstraint("movement_id", "user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    movement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(CapitalMovement.id))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
