"""Prêts à l'entreprise et leurs remboursements, en ajout seul.

Prêteur : un associé (identifiant seulement) ou un tiers (son nom, personne sans compte Jini,
registre des traitements). Distincts du capital (SPEC §6.B).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.capital.models import Shareholder
from jini.db.base import Base
from jini.identity.models import User


class CompanyLoan(Base):
    __tablename__ = "company_loans"
    __table_args__ = (
        CheckConstraint("lender_kind IN ('shareholder', 'third_party')", name="lender_kind_known"),
        CheckConstraint(
            "(lender_kind = 'shareholder') = (shareholder_id IS NOT NULL) "
            "AND (lender_kind = 'third_party') = (lender_name IS NOT NULL)",
            name="lender_once",
        ),
        CheckConstraint("currency IN ('XAF', 'EUR')", name="currency_known"),
        CheckConstraint("amount_original > 0 AND amount_xaf > 0", name="amounts_positive"),
        CheckConstraint(
            "monthly_interest_rate IS NULL OR monthly_interest_rate BETWEEN 0 AND 100",
            name="rate_range",
        ),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
        CheckConstraint("maturity_on IS NULL OR maturity_on >= granted_on", name="dates_ordered"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    lender_kind: Mapped[str] = mapped_column(String(16))
    shareholder_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Shareholder.id), index=True)
    lender_name: Mapped[str | None] = mapped_column(String(140))
    amount_original: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    currency: Mapped[str] = mapped_column(String(3))
    amount_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    granted_on: Mapped[date] = mapped_column(Date)
    maturity_on: Mapped[date | None] = mapped_column(Date)
    # Taux d'intérêt mensuel convenu, en pourcentage (gardé, jamais calculé par Jini).
    monthly_interest_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    conditions: Mapped[str | None] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LoanRepayment(Base):
    __tablename__ = "loan_repayments"
    __table_args__ = (
        CheckConstraint("kind IN ('principal', 'interest')", name="kind_known"),
        CheckConstraint("currency IN ('XAF', 'EUR')", name="currency_known"),
        CheckConstraint("amount_original > 0 AND amount_xaf > 0", name="amounts_positive"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    loan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(CompanyLoan.id), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    amount_original: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    currency: Mapped[str] = mapped_column(String(3))
    amount_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    paid_on: Mapped[date] = mapped_column(Date)
    rationale: Mapped[str] = mapped_column(Text)
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LoanInterestTerms(Base):
    """Méthode de calcul des intérêts d'un prêt (policies.interest), proposée par la finance.

    Sans validation exigée au moment de la proposition (réglage), elle s'applique tout de suite ;
    sinon elle attend la validation du Président. La dernière méthode appliquée fait foi.
    """

    __tablename__ = "loan_interest_terms"
    __table_args__ = (
        CheckConstraint("method IN ('none', 'simple', 'compound')", name="method_known"),
        CheckConstraint("day_count IN ('30_360', 'actual_365')", name="day_count_known"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    loan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(CompanyLoan.id), index=True)
    method: Mapped[str] = mapped_column(String(16))
    day_count: Mapped[str] = mapped_column(String(16))
    rationale: Mapped[str] = mapped_column(Text)
    needs_approval: Mapped[bool] = mapped_column(Boolean)
    proposed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    proposed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LoanInterestReview(Base):
    """Validation ou refus (motivé) d'une méthode d'intérêts par le Président, une seule fois."""

    __tablename__ = "loan_interest_reviews"
    __table_args__ = (
        CheckConstraint("outcome IN ('approved', 'rejected')", name="outcome_known"),
        CheckConstraint("outcome = 'approved' OR char_length(reason) >= 3", name="reason_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    terms_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(LoanInterestTerms.id), unique=True)
    outcome: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
