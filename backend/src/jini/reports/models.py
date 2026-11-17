"""Signalements (SPEC §4.4) : signalement, changements de statut, fil de discussion.

En ajout seul (le rôle applicatif n'a ni UPDATE ni DELETE) : le statut est calculé à partir des
changements ; la donnée signalée n'est jamais modifiée pendant l'examen.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.identity.models import User

OBJECT_TYPES = ("capital_movement",)
KINDS = ("dispute", "error", "omission")
CHANGES = ("under_review", "resolved", "rejected")


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint("object_type IN ('capital_movement')", name="object_type_known"),
        CheckConstraint(f"kind IN {KINDS}", name="kind_known"),
        CheckConstraint("char_length(reason) BETWEEN 3 AND 1000", name="reason_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    object_type: Mapped[str] = mapped_column(String(32))
    object_id: Mapped[uuid.UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(Text)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    # Fondateur désigné (§5.6) ; NULL : personne d'éligible, à porter au registre des décisions.
    handler_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReportChange(Base):
    __tablename__ = "report_changes"
    __table_args__ = (
        CheckConstraint(f"status IN {CHANGES}", name="status_known"),
        CheckConstraint(
            "status = 'under_review' OR char_length(reason) >= 3", name="reason_to_close"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Report.id), index=True)
    status: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    reason: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReportMessage(Base):
    __tablename__ = "report_messages"
    __table_args__ = (CheckConstraint("char_length(body) BETWEEN 1 AND 2000", name="body_length"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Report.id), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    body: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReportReminder(Base):
    """Suivi d'un signalement sans réponse (ADR-0032) : rappel, puis remontée au registre des
    décisions. Une ligne par étape, jamais répétée, en ajout seul."""

    __tablename__ = "report_reminders"
    __table_args__ = (
        CheckConstraint("stage IN ('reminder', 'escalation')", name="stage_known"),
        UniqueConstraint("report_id", "stage"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Report.id))
    stage: Mapped[str] = mapped_column(String(16))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
