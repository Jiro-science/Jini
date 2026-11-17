"""Ancrages et demandes d'ancrage (ADR-0025), en ajout seul : le rôle applicatif n'a ni UPDATE
ni DELETE. La preuve est dans le bucket verrouillé et les mails des fondateurs ; ces tables
servent au suivi (dernier ancrage, demandes en attente)."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, LargeBinary, String, text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base

TRIGGERS = ("daily", "immediate")


class IntegrityAnchor(Base):
    """Tête d'une chaîne au moment d'un ancrage. Un ancrage (`run_id`) couvre toutes les chaînes."""

    __tablename__ = "integrity_anchors"
    __table_args__ = (
        CheckConstraint(f"trigger IN {TRIGGERS}", name="trigger_known"),
        CheckConstraint("sequence >= 0", name="sequence_positive"),
        CheckConstraint("octet_length(head_hash) = 32", name="head_hash_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    run_id: Mapped[uuid.UUID] = mapped_column(index=True)
    chain: Mapped[str] = mapped_column(String(32))
    sequence: Mapped[int] = mapped_column(BigInteger)
    head_hash: Mapped[bytes] = mapped_column(LargeBinary(32))
    anchored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    trigger: Mapped[str] = mapped_column(String(16))
    object_key: Mapped[str] = mapped_column(String(255))


class AnchorRequest(Base):
    """Demande d'ancrage immédiat (RG-32), écrite dans la transaction de l'événement concerné.
    Traitée par le premier ancrage dont l'instant la suit."""

    __tablename__ = "anchor_requests"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    # Code de l'événement (ex. « bootstrap.executed ») : jamais de donnée personnelle.
    reason: Mapped[str] = mapped_column(String(64))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
