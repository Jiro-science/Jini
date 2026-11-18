"""Réglages courants (SPEC §7.2) : chaque changement est une ligne, en ajout seul (RG-18).

La valeur en vigueur d'un réglage est la dernière saisie ; sans ligne, la configuration s'applique.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.identity.models import User


class SettingChange(Base):
    __tablename__ = "setting_changes"
    __table_args__ = (
        CheckConstraint("char_length(value) BETWEEN 1 AND 120", name="value_length"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    # Ordre d'enregistrement : la dernière ligne fait foi (l'horodatage peut se répéter).
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    key: Mapped[str] = mapped_column(String(64), index=True)
    value: Mapped[str] = mapped_column(String(120))
    rationale: Mapped[str] = mapped_column(Text)
    changed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
