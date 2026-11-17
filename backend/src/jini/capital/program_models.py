"""Programmes d'investissement, phases et levées (SPEC §6.B), en ajout seul.

Un programme dit ce que finance l'argent levé, découpé en phases avec leur pourquoi. Une levée
fixe un prix de référence par une décision effective du registre des décisions (prix « tous »
et, s'il y a lieu, prix « fondateurs », RG-08) ; elle peut financer un programme, voire une
phase. Le prix est copié dans chaque souscription rattachée (RG-07).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.decisions.models import Decision
from jini.identity.models import User


class InvestmentProgram(Base):
    __tablename__ = "investment_programs"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 3 AND 120", name="name_length"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(120))
    rationale: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProgramPhase(Base):
    __tablename__ = "program_phases"
    __table_args__ = (
        UniqueConstraint("program_id", "position"),
        CheckConstraint("position BETWEEN 1 AND 50", name="position_range"),
        CheckConstraint("char_length(name) BETWEEN 2 AND 120", name="name_length"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    program_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(InvestmentProgram.id), index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    rationale: Mapped[str] = mapped_column(Text)


class FundingRound(Base):
    __tablename__ = "funding_rounds"
    __table_args__ = (
        CheckConstraint("reference_price > 0", name="reference_price_positive"),
        CheckConstraint(
            "founder_price IS NULL OR founder_price > 0", name="founder_price_positive"
        ),
        CheckConstraint("valuation_xaf IS NULL OR valuation_xaf > 0", name="valuation_positive"),
        CheckConstraint("phase_id IS NULL OR program_id IS NOT NULL", name="phase_needs_program"),
        CheckConstraint("char_length(name) BETWEEN 3 AND 120", name="name_length"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(120))
    # Le prix est fixé par une décision effective (SPEC §6.B).
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Decision.id))
    program_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(InvestmentProgram.id))
    phase_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(ProgramPhase.id))
    reference_price: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    founder_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    valuation_xaf: Mapped[Decimal | None] = mapped_column(Numeric(20, 0))
    opened_on: Mapped[date] = mapped_column(Date)
    rationale: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
