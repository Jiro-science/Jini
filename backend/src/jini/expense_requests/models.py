"""Demandes de dépense et bénéficiaires extérieurs (SPEC §6.C, §8, ADR-0066).

Tout est en ajout seul (RG-03) : l'état d'une demande se calcule à partir de ses événements et de
ses dépenses liées (`jini.policies.expense_requests`). Un versement est une dépense existante
(`Expense.request_id`) : aucun second système de paiement.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.capital.program_models import InvestmentProgram, ProgramPhase
from jini.commitments.models import Commitment
from jini.db.base import Base
from jini.expenses.models import ExpenseCategory
from jini.files.models import StoredFile
from jini.identity.models import User
from jini.objectives.models import Objective
from jini.organisation.models import Department


class ExternalPayee(Base):
    """Fournisseur (société) ou prestataire (personne) payé par l'entreprise ; pas un partenaire.

    Les personnes de Jini voient le nom ; contact et moyen de paiement : la finance seule."""

    __tablename__ = "external_payees"
    __table_args__ = (
        CheckConstraint("kind IN ('company', 'person')", name="kind_known"),
        CheckConstraint("char_length(name) BETWEEN 2 AND 140", name="name_length"),
        CheckConstraint("char_length(contact) BETWEEN 3 AND 140", name="contact_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(140))
    kind: Mapped[str] = mapped_column(String(16))
    contact: Mapped[str | None] = mapped_column(String(140))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ExternalPayeeMethod(Base):
    """Moyen de paiement d'un bénéficiaire extérieur : mêmes contrôles que `PayoutMethod`. Chaque
    changement ajoute une ligne, la dernière fait foi et repasse « à vérifier » (RG-65)."""

    __tablename__ = "external_payee_methods"
    __table_args__ = (
        CheckConstraint("kind IN ('bank', 'mobile_money')", name="kind_known"),
        CheckConstraint(
            "kind <> 'bank' OR (rib ~ '^[A-Z0-9]{23}$' AND operator IS NULL AND phone IS NULL)",
            name="bank_complete",
        ),
        CheckConstraint(
            "kind <> 'mobile_money' OR (operator IN ('airtel', 'moov') "
            "AND phone ~ '^[+]241[0-9]{8,9}$' AND rib IS NULL)",
            name="mobile_complete",
        ),
        CheckConstraint("char_length(holder) BETWEEN 3 AND 140", name="holder_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    payee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(ExternalPayee.id), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    holder: Mapped[str] = mapped_column(String(140))
    rib: Mapped[str | None] = mapped_column(String(23))
    operator: Mapped[str | None] = mapped_column(String(16))
    phone: Mapped[str | None] = mapped_column(String(16))
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ExternalPayeeEvent(Base):
    """Vérifié par la finance (pour ce moyen de paiement-là), ou archivé avec un pourquoi."""

    __tablename__ = "external_payee_events"
    __table_args__ = (
        CheckConstraint("kind IN ('verified', 'archived')", name="kind_known"),
        CheckConstraint("kind <> 'archived' OR char_length(reason) >= 3", name="reason_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    payee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(ExternalPayee.id), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    # Moyen vérifié ; aucun : bénéficiaire payé en espèces ou par carte.
    method_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(ExternalPayeeMethod.id))
    reason: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ExpenseRequest(Base):
    __tablename__ = "expense_requests"
    __table_args__ = (
        CheckConstraint("currency IN ('XAF', 'EUR')", name="currency_known"),
        CheckConstraint("funding IN ('company', 'advance', 'refund')", name="funding_known"),
        CheckConstraint("amount_original > 0 AND amount_xaf > 0", name="amounts_positive"),
        CheckConstraint("circuit_amount_xaf >= amount_xaf", name="circuit_amount_covers"),
        CheckConstraint("char_length(description) BETWEEN 3 AND 500", name="description_length"),
        CheckConstraint("char_length(rationale) BETWEEN 3 AND 500", name="rationale_length"),
        CheckConstraint("beneficiary_id IS NULL OR payee_id IS NULL", name="one_beneficiary"),
        CheckConstraint(
            "(conflict_id IS NULL) = (conflict_reason IS NULL) "
            "AND char_length(conflict_reason) BETWEEN 3 AND 200",
            name="conflict_whole",
        ),
        CheckConstraint(
            "periodicity IN ('monthly', 'quarterly', 'yearly')", name="periodicity_known"
        ),
        CheckConstraint("phase_id IS NULL OR program_id IS NOT NULL", name="phase_needs_program"),
        CheckConstraint("surplus_of_id <> id AND linked_to_id <> id", name="not_itself"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Department.id), index=True)
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(ExpenseCategory.id))
    description: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    # Montant estimé, celui que le circuit accorde.
    amount_original: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    currency: Mapped[str] = mapped_column(String(3))
    amount_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    # Montant comparé au seuil : le total avec le surplus ou l'autre pôle (jamais de découpage).
    circuit_amount_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    wanted_on: Mapped[date] = mapped_column(Date)
    # « Qui paie ? »
    funding: Mapped[str] = mapped_column(String(16))
    # Ni l'un ni l'autre : le demandeur lui-même.
    beneficiary_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id), index=True)
    payee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(ExternalPayee.id), index=True)
    # Conflit d'intérêts : la personne de Jini liée au bénéficiaire, et le lien.
    conflict_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    conflict_reason: Mapped[str | None] = mapped_column(String(200))
    objective_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Objective.id))
    program_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(InvestmentProgram.id))
    phase_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(ProgramPhase.id))
    # Abonnement : l'accord crée un engagement récurrent.
    periodicity: Mapped[str | None] = mapped_column(String(16))
    # Achat durable : fiche de patrimoine proposée à la clôture.
    durable: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Supplément demandé pour une demande déjà accordée.
    surplus_of_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jini.expense_requests.id"), index=True
    )
    # Même achat, partagé avec un autre pôle.
    linked_to_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jini.expense_requests.id"), index=True
    )
    over_budget: Mapped[bool] = mapped_column(Boolean)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ExpenseRequestInstallment(Base):
    __tablename__ = "expense_request_installments"
    __table_args__ = (
        UniqueConstraint("request_id", "position"),
        CheckConstraint("amount_original > 0 AND amount_xaf > 0", name="amounts_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(ExpenseRequest.id))
    position: Mapped[int] = mapped_column(Integer)
    due_on: Mapped[date] = mapped_column(Date)
    amount_original: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    amount_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))


class ExpenseRequestFile(Base):
    """Devis joint à la demande, ou justificatif d'une avance de frais."""

    __tablename__ = "expense_request_files"
    __table_args__ = (
        UniqueConstraint("request_id", "file_id"),
        CheckConstraint("kind IN ('quote', 'receipt')", name="kind_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(ExpenseRequest.id))
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id))
    kind: Mapped[str] = mapped_column(String(16))


class ExpenseRequestEvent(Base):
    """Étapes d'une demande ; aussi inscrites dans la chaîne « validations »."""

    __tablename__ = "expense_request_events"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('approved', 'rejected', 'cancelled', 'extended', 'expired', 'justified', "
            "'closed')",
            name="kind_known",
        ),
        CheckConstraint(
            "kind NOT IN ('rejected', 'cancelled', 'extended') OR char_length(reason) >= 3",
            name="reason_required",
        ),
        CheckConstraint(
            "(kind = 'justified') = (spent_xaf IS NOT NULL AND purchased_on IS NOT NULL) "
            "AND spent_xaf >= 0",
            name="justified_whole",
        ),
        CheckConstraint("actor_id IS NOT NULL OR kind = 'expired'", name="actor_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(ExpenseRequest.id), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    # Aucun : Jini, à l'expiration.
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    reason: Mapped[str | None] = mapped_column(Text)
    # Accord et prolongation : dernier jour pour un premier versement.
    until: Mapped[date | None] = mapped_column(Date)
    # Avance justifiée : ce que l'achat a coûté, et quand.
    spent_xaf: Mapped[Decimal | None] = mapped_column(Numeric(20, 0))
    purchased_on: Mapped[date | None] = mapped_column(Date)
    # Abonnement accordé : l'engagement créé.
    commitment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Commitment.id))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ExpenseRequestReminder(Base):
    """Rappel envoyé par le worker, une fois par échéance."""

    __tablename__ = "expense_request_reminders"
    __table_args__ = (
        CheckConstraint("kind IN ('expiring', 'advance_late')", name="kind_known"),
        UniqueConstraint("request_id", "kind", "due_on"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(ExpenseRequest.id))
    kind: Mapped[str] = mapped_column(String(16))
    due_on: Mapped[date] = mapped_column(Date)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
