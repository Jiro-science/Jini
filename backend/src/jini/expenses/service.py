"""Circuit des dépenses appliqué aux données : titulaires des rôles, pôles, statut calculé."""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import ColumnElement, Engine, exists, or_, select
from sqlalchemy.orm import Session

from jini.bootstrap.status import confirmed_runs
from jini.capital.notify import notify
from jini.capital.service import holders
from jini.circuits.service import rules_for
from jini.dates import local_day
from jini.expenses.models import (
    Expense,
    ExpenseCorrection,
    ExpenseCorrectionDecision,
    ExpenseEvent,
    ExpenseFile,
    ExpensePayment,
    ExpenseReminder,
)
from jini.files.models import StoredFile
from jini.identity.models import FunctionAssignment, User
from jini.identity.permissions import roles_of_many
from jini.identity.roles import Function
from jini.mail import MailSender, NotificationTitle
from jini.policies import expense_corrections as correction_policy
from jini.policies import expenses as policy

# Chaîne des événements de validation (SPEC §8.1 : « validations »).
CHAIN = "validations"


def _active(at: datetime) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    return (
        FunctionAssignment.started_at <= at,
        or_(FunctionAssignment.ended_at.is_(None), FunctionAssignment.ended_at > at),
    )


def departments_of(db: Session, user_id: uuid.UUID, at: datetime) -> frozenset[uuid.UUID]:
    """Pôles où la personne exerce une fonction en cours (initialisation confirmée, ADR-0022)."""
    rows = db.execute(
        select(FunctionAssignment.department_id, FunctionAssignment.bootstrap_run_id).where(
            FunctionAssignment.user_id == user_id,
            FunctionAssignment.department_id.is_not(None),
            *_active(at),
        )
    ).all()
    runs = {run for _, run in rows if run is not None}
    confirmed = confirmed_runs(db, runs) if runs else frozenset()
    return frozenset(
        department
        for department, run in rows
        if department is not None and (run is None or run in confirmed)
    )


def heads_by_department(
    db: Session, department_ids: Collection[uuid.UUID], at: datetime
) -> dict[uuid.UUID, frozenset[uuid.UUID]]:
    """Responsables actifs de chaque pôle (initialisation non confirmée exclue par les rôles)."""
    candidates = db.execute(
        select(FunctionAssignment.department_id, FunctionAssignment.user_id)
        .join(User, User.id == FunctionAssignment.user_id)
        .where(
            FunctionAssignment.function == Function.DEPARTMENT_HEAD,
            FunctionAssignment.department_id.in_(department_ids),
            User.status == "active",
            *_active(at),
        )
    ).all()
    roles = roles_of_many(db, {uid for _, uid in candidates}, at) if candidates else {}
    heads: dict[uuid.UUID, set[uuid.UUID]] = {d: set() for d in department_ids}
    for department, uid in candidates:
        if department is not None and Function.DEPARTMENT_HEAD in roles[uid].functions:
            heads[department].add(uid)
    return {d: frozenset(found) for d, found in heads.items()}


def heads_of(db: Session, department_id: uuid.UUID, at: datetime) -> frozenset[uuid.UUID]:
    return heads_by_department(db, [department_id], at)[department_id]


def circuits_for(
    db: Session, department_ids: Iterable[uuid.UUID], at: datetime
) -> dict[uuid.UUID, policy.Circuit]:
    """Le circuit de chaque pôle, en un nombre fixe de requêtes."""
    wanted = set(department_ids)
    if not wanted:
        return {}
    role_holders, rules = holders(db, at), rules_for(db, "expense")
    return {
        department: policy.Circuit(
            department_heads=heads,
            finance=role_holders.finance,
            presidents=role_holders.presidents,
            general_managers=role_holders.general_managers,
            founders=role_holders.founders,
            rules=rules,
        )
        for department, heads in heads_by_department(db, wanted, at).items()
    }


def circuit_for(db: Session, department_id: uuid.UUID, at: datetime) -> policy.Circuit:
    return circuits_for(db, [department_id], at)[department_id]


def events_of(db: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, list[ExpenseEvent]]:
    result: dict[uuid.UUID, list[ExpenseEvent]] = defaultdict(list)
    ids = list(ids)
    if not ids:
        return result
    for event in db.scalars(
        select(ExpenseEvent)
        .where(ExpenseEvent.expense_id.in_(ids))
        .order_by(ExpenseEvent.occurred_at, ExpenseEvent.id)
    ):
        result[event.expense_id].append(event)
    return result


def payments_of(db: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, ExpensePayment]:
    """Paiement ou annulation de chaque dépense (une ligne au plus par dépense)."""
    ids = list(ids)
    if not ids:
        return {}
    return {
        p.expense_id: p
        for p in db.scalars(select(ExpensePayment).where(ExpensePayment.expense_id.in_(ids)))
    }


@dataclass(frozen=True)
class Correction:
    row: ExpenseCorrection
    decision: ExpenseCorrectionDecision | None

    @property
    def decided(self) -> str | None:
        """Le reste d'une avance rendu est constaté, pas proposé : il compte aussitôt (RG-67)."""
        if self.row.returned_on is not None:
            return "approved"
        return self.decision.kind if self.decision else None

    @property
    def counted_at(self) -> datetime | None:
        """Quand la correction s'est mise à compter ; None : refusée ou en attente."""
        if self.decided != "approved":
            return None
        return self.decision.occurred_at if self.decision else self.row.proposed_at

    @property
    def policy(self) -> correction_policy.Correction:
        return correction_policy.Correction(
            self.row.proposed_by, self.row.difference_xaf, self.decided
        )


def corrections_of(db: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, list[Correction]]:
    """Corrections de chaque dépense payée, dans l'ordre, avec leur décision (ADR-0055)."""
    found: dict[uuid.UUID, list[Correction]] = defaultdict(list)
    ids = list(ids)
    if not ids:
        return found
    for row, decision in db.execute(
        select(ExpenseCorrection, ExpenseCorrectionDecision)
        .outerjoin(
            ExpenseCorrectionDecision,
            ExpenseCorrectionDecision.correction_id == ExpenseCorrection.id,
        )
        .where(ExpenseCorrection.expense_id.in_(ids))
        .order_by(ExpenseCorrection.proposed_at, ExpenseCorrection.id)
    ):
        found[row.expense_id].append(Correction(row, decision))
    return found


def corrected(amount: Decimal, corrections: Iterable[Correction]) -> Decimal:
    """Montant qui compte : celui de la dépense et ses corrections validées."""
    return correction_policy.corrected_amount(amount, [c.policy for c in corrections])


def as_policy(row: Expense, events: list[ExpenseEvent]) -> policy.Expense:
    return policy.Expense(
        author=row.author_id,
        amount_xaf=row.amount_xaf,
        approvals=tuple(e.actor_id for e in events if e.kind == "approved"),
        rejected=any(e.kind == "rejected" for e in events),
        cancelled=any(e.kind == "cancelled" for e in events),
        over_budget=row.over_budget,
        excluded=frozenset(p for p in (row.beneficiary_id, row.conflict_id) if p is not None),
        granted=row.request_id is not None,
    )


def own_files(
    db: Session, user_id: uuid.UUID, file_ids: Iterable[uuid.UUID]
) -> list[uuid.UUID] | None:
    """Fichiers à joindre, sans doublon ; None si l'un n'est pas à cette personne."""
    wanted = list(dict.fromkeys(file_ids))
    if not wanted:
        return []
    owned = set(
        db.scalars(
            select(StoredFile.id).where(
                StoredFile.id.in_(wanted), StoredFile.uploaded_by == user_id
            )
        )
    )
    return wanted if owned == set(wanted) else None


def threshold(settings: object) -> Decimal | None:
    value = getattr(settings, "expense_double_validation_xaf", None)
    return value if isinstance(value, Decimal) else None


def remind_missing_receipts(
    engine: Engine,
    sender: MailSender,
    at: datetime,
    *,
    author_days: int,
    validator_days: int,
    limit: Decimal | None,
) -> int:
    """Worker, chaque jour : rappels de justificatif manquant (SPEC §6.C, ADR-0031).

    Les jours se comptent depuis la saisie ; pour une avance de frais, depuis la date de l'achat.
    - après `author_days` jours sans justificatif : rappel à l'auteur ;
    - après `validator_days` jours : l'auteur à nouveau, et le valideur attendu (la finance si la
      dépense est déjà approuvée ; le Président et la finance si elle est bloquée).
    Un seul mail par étape (table `expense_reminders`) ; rien pour une dépense refusée ou
    annulée. Le mail ne contient aucune donnée (modèle typé, lien vers Jini)."""
    sent = 0
    stages = (("validator", validator_days), ("author", author_days))
    with Session(engine) as db, db.begin():
        rows = db.scalars(
            select(Expense).where(
                Expense.submitted_at <= at - timedelta(days=min(author_days, validator_days)),
                ~exists().where(ExpenseFile.expense_id == Expense.id),
            )
        ).all()
        events = events_of(db, [r.id for r in rows])
        done = {
            (expense_id, stage)
            for expense_id, stage in db.execute(
                select(ExpenseReminder.expense_id, ExpenseReminder.stage).where(
                    ExpenseReminder.expense_id.in_([r.id for r in rows])
                )
            )
        }
        for row in rows:
            current = as_policy(row, events[row.id])
            if current.closed:
                continue
            waited = (local_day(at) - row.purchase_on).days if row.purchase_on else None
            for stage, days in stages:
                early = (
                    row.submitted_at > at - timedelta(days=days)
                    if waited is None
                    else waited < days
                )
                if early or (row.id, stage) in done:
                    continue
                recipients = {row.author_id}
                if stage == "validator":
                    circuit = circuit_for(db, row.department_id, at)
                    waiting = policy.expected(current, circuit, limit)
                    if waiting is None:
                        recipients |= circuit.finance
                    elif waiting:
                        recipients |= waiting
                    else:
                        recipients |= circuit.presidents | circuit.finance
                db.add(ExpenseReminder(expense_id=row.id, stage=stage, sent_at=at))
                # L'étape « valideur » couvre aussi l'auteur : son étape est close avec elle.
                if stage == "validator" and (row.id, "author") not in done:
                    db.add(ExpenseReminder(expense_id=row.id, stage="author", sent_at=at))
                sent += notify(db, sender, recipients, NotificationTitle.EXPENSE_RECEIPT_MISSING)
                break
    return sent
