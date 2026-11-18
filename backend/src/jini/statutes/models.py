"""Paramètres statutaires (SPEC §7.1, §5.5) : propositions de valeur et événements du circuit.

En ajout seul : une valeur ne se modifie jamais, une nouvelle proposition la remplace une fois
effective. La valeur en vigueur d'un paramètre est celle de la dernière proposition effective ;
le statut d'une proposition est calculé à partir de ses événements (§5.1).
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from jini.capital.models import EVENT_KINDS
from jini.db.base import Base
from jini.decisions.models import Decision
from jini.identity.models import User


class StatutoryChange(Base):
    __tablename__ = "statutory_changes"
    __table_args__ = (
        CheckConstraint("char_length(value) BETWEEN 1 AND 500", name="value_length"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    # Clé du catalogue `jini.policies.statutes` (vérifiée par la route).
    key: Mapped[str] = mapped_column(String(64), index=True)
    value: Mapped[str] = mapped_column(Text)
    # §5.5 : toute modification est liée à une décision effective du registre.
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Decision.id))
    rationale: Mapped[str] = mapped_column(Text)
    proposed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    proposed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StatutoryChangeEvent(Base):
    __tablename__ = "statutory_change_events"
    __table_args__ = (
        CheckConstraint(f"kind IN {EVENT_KINDS}", name="kind_known"),
        CheckConstraint(
            "kind NOT IN ('rejected', 'opposed') OR char_length(reason) >= 3",
            name="reason_required",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    change_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StatutoryChange.id), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    reason: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
