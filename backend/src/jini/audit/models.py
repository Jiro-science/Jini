"""Tables du journal d'audit.

- `audit_events` : en ajout seul (le rôle applicatif n'a ni UPDATE ni DELETE), chaînée par
  empreintes ; ne contient que des UUID et des codes, jamais de donnée personnelle (D48).
- `audit_event_contexts` : adresse IP et appareil de l'événement, HORS de la chaîne, pour pouvoir
  les purger au bout de 12 mois sans casser la chaîne (ADR-0010).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.elements import conv

from jini.db.base import Base


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        UniqueConstraint("chain", "sequence", name=conv("uq_audit_events_chain_sequence")),
        CheckConstraint("sequence > 0", name="sequence_positive"),
        CheckConstraint("category IN ('business', 'security')", name="category_known"),
        CheckConstraint("octet_length(hash) = 32", name="hash_length"),
        CheckConstraint("octet_length(previous_hash) = 32", name="previous_hash_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    chain: Mapped[str] = mapped_column(String(32))
    sequence: Mapped[int] = mapped_column(BigInteger)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    category: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(64))
    actor_id: Mapped[uuid.UUID | None] = mapped_column()
    resource_type: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[uuid.UUID | None] = mapped_column()
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    rationale: Mapped[str | None] = mapped_column(Text)
    previous_hash: Mapped[bytes] = mapped_column(LargeBinary(32))
    hash: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)


class AuditEventContext(Base):
    __tablename__ = "audit_event_contexts"

    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(AuditEvent.id), primary_key=True)
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
