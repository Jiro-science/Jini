"""Décisions inscrites et leurs confirmations (#17, ADR-0017), en ajout seul.

Une décision est prise hors de Jini ; Jini l'inscrit (date, intitulé, résumé, document lié).
Inscrite par le Président, elle prend effet tout de suite ; par la finance, à la confirmation du
Président. Seul effet pour l'instant : lever ou annuler un mouvement de capital suspendu (§5.2).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from jini.capital.models import CapitalMovement
from jini.db.base import Base
from jini.files.models import StoredFile
from jini.identity.models import User


class Decision(Base):
    __tablename__ = "decisions"
    __table_args__ = (
        CheckConstraint("char_length(title) BETWEEN 3 AND 200", name="title_length"),
        CheckConstraint("char_length(summary) BETWEEN 3 AND 2000", name="summary_length"),
        CheckConstraint(
            "capital_outcome IS NULL OR capital_outcome IN ('lift', 'cancel')",
            name="capital_outcome_known",
        ),
        CheckConstraint(
            "(capital_movement_id IS NULL) = (capital_outcome IS NULL)",
            name="capital_effect_complete",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    decided_on: Mapped[date] = mapped_column(Date)
    title: Mapped[str] = mapped_column(String(200))
    # Texte libre chaîné : jamais de donnée personnelle inutile (rappel affiché à la saisie).
    summary: Mapped[str] = mapped_column(Text)
    file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(StoredFile.id))
    capital_movement_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(CapitalMovement.id))
    capital_outcome: Mapped[str | None] = mapped_column(String(8))
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DecisionConfirmation(Base):
    __tablename__ = "decision_confirmations"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Decision.id), unique=True)
    confirmed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
