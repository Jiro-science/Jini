"""Paie (SPEC §6.J, §8.3, ADR-0048) : tout en ajout seul.

- `employment_contracts` : fiche contrat ; la dernière ligne d'une personne vaut.
- `payroll_items` : éléments variables du mois ; une erreur s'annule par une ligne liée.
- `payslips` : fiches de paie (PDF). Une correction est une fiche rectificative liée (RG-26).
  Les montants importés servent au contrôle et aux totaux ; Jini n'en calcule aucun (RG-27).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.files.models import StoredFile
from jini.identity.models import User
from jini.organisation.models import Department
from jini.policies.payroll import CONTRACT_TYPES, ITEM_KINDS

FIRST_OF_MONTH = "EXTRACT(day FROM period) = 1"


class EmploymentContract(Base):
    __tablename__ = "employment_contracts"
    __table_args__ = (
        CheckConstraint(f"contract_type IN {CONTRACT_TYPES}", name="type_known"),
        CheckConstraint("base_salary_xaf >= 0", name="salary_positive"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
        CheckConstraint("ended_on IS NULL OR ended_on >= hired_on", name="dates_ordered"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    job_title: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Department.id))
    contract_type: Mapped[str] = mapped_column(String(16))
    hired_on: Mapped[date] = mapped_column(Date)
    ended_on: Mapped[date | None] = mapped_column(Date)
    base_salary_xaf: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    rationale: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PayrollItem(Base):
    __tablename__ = "payroll_items"
    __table_args__ = (
        CheckConstraint(f"kind IN {ITEM_KINDS}", name="kind_known"),
        CheckConstraint(FIRST_OF_MONTH, name="first_of_month"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    period: Mapped[date] = mapped_column(Date, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    # Montant en XAF, heures ou jours, selon le type.
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    rationale: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PayrollItemCancellation(Base):
    __tablename__ = "payroll_item_cancellations"
    __table_args__ = (CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),)

    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(PayrollItem.id), primary_key=True)
    rationale: Mapped[str] = mapped_column(Text)
    cancelled_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    cancelled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Payslip(Base):
    __tablename__ = "payslips"
    __table_args__ = (
        CheckConstraint(FIRST_OF_MONTH, name="first_of_month"),
        CheckConstraint("source IN ('uploaded', 'generated')", name="source_known"),
        CheckConstraint(
            "(rectifies_id IS NULL) = (rationale IS NULL)", name="rectification_explained"
        ),
        CheckConstraint(
            "num_nulls(gross_xaf, deductions_xaf, net_xaf) IN (0, 3)", name="amounts_together"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    period: Mapped[date] = mapped_column(Date, index=True)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id), unique=True)
    source: Mapped[str] = mapped_column(String(16))
    template_version: Mapped[int | None] = mapped_column(Integer)
    rectifies_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jini.payslips.id"), unique=True
    )
    rationale: Mapped[str | None] = mapped_column(Text)
    gross_xaf: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    deductions_xaf: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    net_xaf: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
