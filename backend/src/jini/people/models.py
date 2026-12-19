"""Liens d'inscription (SPEC §3.4, #19, D33, D52), en ajout seul.

Un lien à durée limitée (réglage `signup_link_days`) permet à une personne non listée de créer
son compte. Le compte reste **en attente**, sans aucun droit ni accès à Jini, jusqu'à ce qu'une
décision du registre lui donne une qualité ou une fonction (ADR-0017). Un lien ne sert qu'une fois.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, LargeBinary, String
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.identity.models import User


class SignupLink(Base):
    __tablename__ = "signup_links"
    __table_args__ = (
        CheckConstraint("purpose IN ('shareholder', 'employee')", name="purpose_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    # Pour qui le lien est fait : un futur associé ou un futur employé (information de la
    # décision à prendre ensuite ; le lien ne donne aucun droit).
    purpose: Mapped[str] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(String(160))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SignupUse(Base):
    __tablename__ = "signup_uses"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    link_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(SignupLink.id), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), unique=True)
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
