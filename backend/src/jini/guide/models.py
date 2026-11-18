"""Lecture de la notice d'information : une ligne par personne et par version, en ajout seul.

Preuve que la notice a été présentée (D47) ; une nouvelle version la fait relire.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.identity.models import User


class NoticeAcknowledgement(Base):
    __tablename__ = "notice_acknowledgements"
    __table_args__ = (UniqueConstraint("user_id", "version"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    version: Mapped[str] = mapped_column(String(16))
    acknowledged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
