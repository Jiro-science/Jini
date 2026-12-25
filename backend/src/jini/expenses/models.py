"""Dépenses (SPEC §6.C, §5.3) : catégories, dépenses, justificatifs, validations.

Tout est en ajout seul (« rien ne s'efface », RG-03) ; le statut de validation est calculé à partir
des événements par `jini.policies.expenses`. Une dépense avancée par un employé est une note de
frais (remboursement sur son RIB, visible de la finance seule, au lot du paiement).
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
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.files.models import StoredFile
from jini.identity.models import User
from jini.organisation.models import Department


class ExpenseCategory(Base):
    __tablename__ = "expense_categories"
    __table_args__ = (CheckConstraint("char_length(name) BETWEEN 2 AND 80", name="name_length"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(80), unique=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Expense(Base):
    __tablename__ = "expenses"
    __table_args__ = (
        CheckConstraint("currency IN ('XAF', 'EUR')", name="currency_known"),
        CheckConstraint("paid_by IN ('company', 'employee')", name="paid_by_known"),
        CheckConstraint("amount_original > 0 AND amount_xaf > 0", name="amounts_positive"),
        CheckConstraint("char_length(description) BETWEEN 3 AND 500", name="description_length"),
        CheckConstraint("char_length(rationale) BETWEEN 3 AND 500", name="rationale_length"),
        CheckConstraint("due_on IS NULL OR due_on >= spent_on", name="due_after_spent"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Department.id), index=True)
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(ExpenseCategory.id))
    amount_original: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    currency: Mapped[str] = mapped_column(String(3))
    amount_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    spent_on: Mapped[date] = mapped_column(Date)
    # Dépense à venir (§6.C) : échéance de paiement ; passée sans paiement → en retard.
    due_on: Mapped[date | None] = mapped_column(Date)
    description: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    paid_by: Mapped[str] = mapped_column(String(16))
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Fait dépasser le budget du mois de son pôle, constaté à la saisie (RG-61).
    over_budget: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Versement d'une demande de dépense accordée (RG-63) ; l'accord vient d'elle.
    request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jini.expense_requests.id"), index=True
    )
    # Repris de la demande : le collègue bénéficiaire, et la personne liée au bénéficiaire.
    beneficiary_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    conflict_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    # Avance de frais : date prévue de l'achat, d'où partent les rappels de justificatif.
    purchase_on: Mapped[date | None] = mapped_column(Date)


class ExpenseFile(Base):
    __tablename__ = "expense_files"
    __table_args__ = (UniqueConstraint("expense_id", "file_id"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    expense_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Expense.id))
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id))


class ExpenseReminder(Base):
    """Rappel de justificatif manquant envoyé (un par étape, jamais répété, ADR-0031)."""

    __tablename__ = "expense_reminders"
    __table_args__ = (
        CheckConstraint("stage IN ('author', 'validator')", name="stage_known"),
        UniqueConstraint("expense_id", "stage"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    expense_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Expense.id))
    stage: Mapped[str] = mapped_column(String(16))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ExpenseEvent(Base):
    """Validation, refus, ou annulation par l'auteur (RG-52), les deux derniers avec un motif ;
    aussi inscrit dans la chaîne « validations »."""

    __tablename__ = "expense_events"
    __table_args__ = (
        CheckConstraint("kind IN ('approved', 'rejected', 'cancelled')", name="kind_known"),
        CheckConstraint("kind = 'approved' OR char_length(reason) >= 3", name="reason_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    expense_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Expense.id), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    reason: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ExpensePayment(Base):
    """Paiement ou annulation par la finance, définitif (SPEC §6.C) ; ajout seul.

    Une seule ligne par dépense ; une erreur se corrige par une écriture liée, jamais en
    modifiant celle-ci. La référence est celle du virement ou du reçu, jamais un RIB.
    """

    __tablename__ = "expense_payments"
    __table_args__ = (
        CheckConstraint("kind IN ('paid', 'cancelled')", name="kind_known"),
        CheckConstraint("kind <> 'paid' OR paid_on IS NOT NULL", name="paid_on_required"),
        CheckConstraint("kind <> 'cancelled' OR char_length(reason) >= 3", name="reason_required"),
        CheckConstraint("char_length(reference) <= 100", name="reference_length"),
        CheckConstraint(
            "means IN ('transfer', 'mobile_money', 'card', 'cash')", name="means_known"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    expense_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Expense.id), unique=True)
    kind: Mapped[str] = mapped_column(String(16))
    paid_on: Mapped[date | None] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(String(100))
    # Virement, mobile money, carte de l'entreprise ou espèces ; vide : non précisé.
    means: Mapped[str | None] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ExpenseCorrection(Base):
    """Correction d'une dépense payée (ADR-0055) : la différence, jamais la dépense elle-même.

    Avec `returned_on`, c'est le reste d'une avance de frais, rendu par l'employé et constaté par la
    finance (RG-67) : l'argent est là, aucune décision n'est attendue."""

    __tablename__ = "expense_corrections"
    __table_args__ = (
        CheckConstraint("difference_xaf <> 0", name="difference_not_zero"),
        CheckConstraint("char_length(rationale) BETWEEN 3 AND 500", name="rationale_length"),
        CheckConstraint("returned_on IS NULL OR difference_xaf < 0", name="return_lowers"),
        CheckConstraint("char_length(reference) <= 100", name="reference_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    expense_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Expense.id), index=True)
    difference_xaf: Mapped[Decimal] = mapped_column(Numeric(20, 0))
    rationale: Mapped[str] = mapped_column(Text)
    proposed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    proposed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    returned_on: Mapped[date | None] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(String(100))


class ExpenseCorrectionDecision(Base):
    """Décision du Président sur une correction : une seule, définitive."""

    __tablename__ = "expense_correction_decisions"
    __table_args__ = (
        CheckConstraint("kind IN ('approved', 'rejected')", name="kind_known"),
        CheckConstraint("kind = 'approved' OR char_length(reason) >= 3", name="reason_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    # Nom écrit : le nom calculé dépasse les 63 caractères de PostgreSQL.
    correction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(ExpenseCorrection.id, name="fk_expense_correction_decisions_correction"),
        unique=True,
    )
    kind: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PayoutMethod(Base):
    """Moyen de remboursement des notes de frais, saisi par l'employé (décision du porteur,
    17 novembre 2026) : virement sur RIB, ou mobile money (Airtel Money, Moov Money).

    Ajout seul : chaque changement ajoute une ligne, la dernière fait foi. Visible en entier par
    la finance seule ; l'employé n'en revoit que la fin. Conservation : durée d'emploi
    (registre des traitements), purge par un rôle dédié, jamais par le rôle applicatif.
    """

    __tablename__ = "payout_methods"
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
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    holder: Mapped[str] = mapped_column(String(140))
    rib: Mapped[str | None] = mapped_column(String(23))
    operator: Mapped[str | None] = mapped_column(String(16))
    phone: Mapped[str | None] = mapped_column(String(16))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
