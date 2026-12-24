"""Dividendes (SPEC §6.B, RG-09) : distribution votée, parts par associé, circuit.

En ajout seul. Une distribution porte la décision d'assemblée qui l'a votée (pas de pourquoi
libre, §4), les montants votés, les paramètres statutaires appliqués (copiés : jamais recalculés)
et une part par associé, calculée à la date de la décision. Même circuit que le capital
(§5.2) : la finance propose, le Président valide, les fondateurs peuvent s'opposer.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.capital.models import EVENT_KINDS, Shareholder
from jini.db.base import Base
from jini.decisions.models import Decision
from jini.identity.models import User


class DividendDistribution(Base):
    __tablename__ = "dividend_distributions"
    __table_args__ = (
        CheckConstraint("fiscal_year BETWEEN 2000 AND 2200", name="fiscal_year_range"),
        CheckConstraint(
            "amount_xaf > 0 AND reserve_allocation_xaf >= 0 AND retained_xaf >= 0 "
            "AND share_capital_xaf > 0 AND reserve_before_xaf >= 0",
            name="amounts_valid",
        ),
        CheckConstraint("rule IN ('pro_rata_shares', 'pro_rata_paid_capital')", name="rule_known"),
        CheckConstraint(
            "(corrects_id IS NULL) = (correction_reason IS NULL) AND corrects_id <> id "
            "AND char_length(correction_reason) BETWEEN 3 AND 500",
            name="correction_whole",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Decision.id))
    fiscal_year: Mapped[int] = mapped_column(Integer)
    profit_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    retained_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    share_capital_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    reserve_before_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    reserve_allocation_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    amount_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    # Paramètres statutaires en vigueur à la proposition (copiés, RG-09).
    reserve_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    reserve_cap: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    rule: Mapped[str] = mapped_column(String(32))
    proposed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    proposed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Correction liée d'une distribution effective, avec son pourquoi (RG-51).
    corrects_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jini.dividend_distributions.id", name="fk_dividend_distributions_corrects"),
        index=True,
    )
    correction_reason: Mapped[str | None] = mapped_column(Text)


class DividendLine(Base):
    __tablename__ = "dividend_lines"
    __table_args__ = (CheckConstraint("weight > 0 AND amount_xaf > 0", name="line_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    distribution_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(DividendDistribution.id), index=True
    )
    shareholder_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Shareholder.id), index=True)
    # Actions ou capital libéré, selon la règle (à la date de la décision).
    weight: Mapped[int] = mapped_column(BigInteger)
    amount_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))


class DividendEvent(Base):
    __tablename__ = "dividend_events"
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
    distribution_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(DividendDistribution.id), index=True
    )
    kind: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    reason: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
