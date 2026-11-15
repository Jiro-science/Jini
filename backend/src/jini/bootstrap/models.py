"""Exécutions de l'initialisation et réponses du Président et des fondateurs (ADR-0022).

Deux tables en ajout seul : le rôle applicatif n'a ni UPDATE ni DELETE. Le statut d'une
exécution (en attente, confirmée, contestée) n'est jamais stocké : il se calcule à partir des
réponses (`jini.policies.bootstrap.run_status`).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.identity.models import User
from jini.policies.bootstrap import ReviewOutcome

OUTCOMES = tuple(str(o) for o in ReviewOutcome)
MAX_REASON = 500


class BootstrapRun(Base):
    """Une exécution de l'initialisation : l'empreinte du fichier, jamais son contenu."""

    __tablename__ = "bootstrap_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    file_sha256: Mapped[bytes] = mapped_column(LargeBinary(32))
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BootstrapReview(Base):
    """Confirmation ou contestation (motif obligatoire) d'une exécution, une par personne."""

    __tablename__ = "bootstrap_reviews"
    __table_args__ = (
        CheckConstraint(f"outcome IN {OUTCOMES}", name="outcome_known"),
        CheckConstraint(
            "(outcome = 'contested') = (reason IS NOT NULL)", name="reason_when_contested"
        ),
        CheckConstraint(f"char_length(reason) <= {MAX_REASON}", name="reason_length"),
        UniqueConstraint("run_id", "user_id"),  # une réponse par personne
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(BootstrapRun.id), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    outcome: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
