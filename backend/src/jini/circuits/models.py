"""Réglage d'un circuit de validation : une ligne par changement, en ajout seul (RG-18).

La dernière ligne d'un circuit fait foi ; sans ligne, le circuit de la SPEC s'applique.
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, String, Text
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.identity.models import User


class CircuitRuleChange(Base):
    __tablename__ = "circuit_rule_changes"
    __table_args__ = (
        CheckConstraint("circuit IN ('expense', 'capital')", name="circuit_known"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
        CheckConstraint("char_length(config) <= 2000", name="config_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    circuit: Mapped[str] = mapped_column(String(32), index=True)
    config: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    changed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
