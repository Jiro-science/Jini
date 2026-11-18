"""Base de valeur d'un apport en nature (SPEC §6.B), en ajout seul.

La méthode statutaire en vigueur à la proposition est copiée (jamais recalculée), avec la
décision qui constate l'accord le cas échéant ; les justificatifs restent ceux du mouvement.
"""

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, String, text
from sqlalchemy.orm import Mapped, mapped_column

from jini.capital.models import CapitalMovement
from jini.db.base import Base
from jini.decisions.models import Decision


class InKindValuation(Base):
    __tablename__ = "in_kind_valuations"
    __table_args__ = (
        CheckConstraint(
            "method IN ('unanimous_agreement', 'contribution_auditor', 'independent_expert', "
            "'invoice_or_quote')",
            name="method_known",
        ),
        CheckConstraint(
            "method <> 'unanimous_agreement' OR decision_id IS NOT NULL", name="agreement_linked"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    movement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(CapitalMovement.id), unique=True)
    method: Mapped[str] = mapped_column(String(32))
    decision_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Decision.id))


class TransferApproval(Base):
    """Décision liée à une cession quand les statuts en exigent une (agrément, inaliénabilité)."""

    __tablename__ = "transfer_approvals"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    movement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(CapitalMovement.id), unique=True)
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Decision.id))
