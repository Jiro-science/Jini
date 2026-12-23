"""Réinitialisations des facteurs (ADR-0014, ADR-0052, #70), en ajout seul.

Une demande, ses confirmations d'identité, puis son exécution : trois tables où l'on n'ajoute
que des lignes. L'état se déduit des lignes présentes (`policies.factor_resets.status`).
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.identity.models import User


class FactorReset(Base):
    __tablename__ = "factor_resets"
    __table_args__ = (
        CheckConstraint("char_length(reason) BETWEEN 3 AND 500", name="reason_length"),
        CheckConstraint("person_id <> opened_by", name="not_for_oneself"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    # Pourquoi : ce que la personne a perdu (téléphone volé, ordinateur changé…).
    reason: Mapped[str] = mapped_column(Text)
    opened_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FactorResetConfirmation(Base):
    """Identité vérifiée en face à face ou en visio, par une personne éligible."""

    __tablename__ = "factor_reset_confirmations"
    __table_args__ = (CheckConstraint("method IN ('in_person', 'video')", name="method_known"),)

    reset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FactorReset.id), primary_key=True)
    confirmed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), primary_key=True)
    method: Mapped[str] = mapped_column(String(16))
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FactorResetExecution(Base):
    """Exécution par l'administrateur technique : sessions fermées, facteurs retirés."""

    __tablename__ = "factor_reset_executions"

    reset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(FactorReset.id), primary_key=True)
    executed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sessions_ended: Mapped[int] = mapped_column(Integer)
    factors_removed: Mapped[int] = mapped_column(Integer)
    # Le mail de récupération est parti (sinon, le refaire depuis la console de Zitadel).
    recovery_sent: Mapped[bool]
