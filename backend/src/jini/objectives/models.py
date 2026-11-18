"""Objectifs (SPEC §6.G) : objectif, pôles concernés, déclinaisons et historique, en ajout seul.

Statut et priorité en vigueur sont les derniers inscrits dans `objective_events` (historique de
chaque modification, §6.G) ; un objectif ou une déclinaison ne se modifie jamais en place.
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, String, Text
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.identity.models import User
from jini.organisation.models import Department


class Objective(Base):
    __tablename__ = "objectives"
    __table_args__ = (
        CheckConstraint("char_length(title) BETWEEN 3 AND 200", name="title_length"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
        CheckConstraint(
            "confidentiality IN ('all', 'management_and_shareholders', 'founders')",
            name="confidentiality_known",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    title: Mapped[str] = mapped_column(String(200))
    # Pourquoi : l'impact attendu (§6.G).
    rationale: Mapped[str] = mapped_column(Text)
    confidentiality: Mapped[str] = mapped_column(String(32))
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ObjectiveDepartment(Base):
    __tablename__ = "objective_departments"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    objective_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Objective.id), index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Department.id))


class ObjectiveItem(Base):
    """Déclinaison d'un objectif (§6.G) ; son statut est dans l'historique."""

    __tablename__ = "objective_items"
    __table_args__ = (CheckConstraint("char_length(title) BETWEEN 3 AND 200", name="title_length"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    objective_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Objective.id), index=True)
    title: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ObjectiveEvent(Base):
    """Statut ou priorité d'un objectif, ou statut d'une déclinaison (`item_id`)."""

    __tablename__ = "objective_events"
    __table_args__ = (
        CheckConstraint("field IN ('status', 'priority')", name="field_known"),
        CheckConstraint(
            "(field = 'status' AND value IN "
            "('to_do', 'in_progress', 'blocked', 'achieved', 'abandoned')) "
            "OR (field = 'priority' AND item_id IS NULL AND value IN "
            "('low', 'medium', 'high', 'urgent'))",
            name="value_known",
        ),
        CheckConstraint(
            "value <> 'abandoned' OR char_length(reason) >= 3", name="abandon_reason_required"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    objective_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Objective.id), index=True)
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(ObjectiveItem.id))
    field: Mapped[str] = mapped_column(String(16))
    value: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
