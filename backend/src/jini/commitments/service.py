"""Engagements récurrents : lecture de l'état, génération des dépenses, « Toujours utile ? ».

Le worker appelle chaque jour `generate_expenses` puis `ask_still_useful`. Une dépense générée
est saisie au nom du référent (il en répond) et suit le circuit 5.3 comme toute autre ; elle
porte l'échéance (dépense à venir) et passe « en retard » si elle n'est pas payée à temps.
"""

import logging
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.budgets.service import over_budget
from jini.capital.notify import notify
from jini.commitments.models import (
    Commitment,
    CommitmentAmount,
    CommitmentEvent,
    CommitmentOccurrence,
    CommitmentReminder,
)
from jini.dates import local_day
from jini.expenses.models import Expense, ExpenseEvent, ExpensePayment
from jini.expenses.service import (
    CHAIN,
    as_policy,
    circuit_for,
    corrected,
    corrections_of,
    events_of,
    threshold,
)
from jini.mail import MailSender, NotificationTitle
from jini.policies import commitments as policy
from jini.policies import expenses as expense_policy

logger = logging.getLogger(__name__)


@dataclass
class State:
    commitment: Commitment
    amounts: list[CommitmentAmount]
    events: list[CommitmentEvent]
    occurrences: list[CommitmentOccurrence]

    @property
    def status(self) -> policy.CommitmentStatus:
        return policy.status([e.kind for e in self.events])

    @property
    def answered(self) -> set[date]:
        return {e.deadline for e in self.events if e.deadline is not None}

    def amount_at(self, on: date) -> Decimal | None:
        return policy.amount_at(self.dated, on)

    @property
    def dated(self) -> list[policy.DatedAmount]:
        return [policy.DatedAmount(a.valid_from, a.amount_xaf, a.recorded_at) for a in self.amounts]

    def pending_deadline(self, today: date) -> date | None:
        c = self.commitment
        return policy.pending_deadline(
            c.termination_deadline,
            policy.Periodicity(c.periodicity),
            c.reminder_days,
            today,
            self.answered,
            self.status,
        )

    def next_due(self, today: date) -> date | None:
        c = self.commitment
        if self.status is policy.CommitmentStatus.STOPPED:
            return None
        done = {o.due_on for o in self.occurrences}
        horizon = policy.add_months(today, 24)
        for due in policy.occurrences(c.first_due_on, policy.Periodicity(c.periodicity), horizon):
            if due >= today and due not in done:
                return due
        return None


def states(db: Session, ids: list[uuid.UUID] | None = None) -> list[State]:
    query = select(Commitment).order_by(Commitment.name)
    if ids is not None:
        query = query.where(Commitment.id.in_(ids))
    rows = list(db.scalars(query))
    keys = [r.id for r in rows]
    amounts: dict[uuid.UUID, list[CommitmentAmount]] = defaultdict(list)
    events: dict[uuid.UUID, list[CommitmentEvent]] = defaultdict(list)
    occurrences: dict[uuid.UUID, list[CommitmentOccurrence]] = defaultdict(list)
    if keys:
        for a in db.scalars(
            select(CommitmentAmount)
            .where(CommitmentAmount.commitment_id.in_(keys))
            .order_by(
                CommitmentAmount.valid_from, CommitmentAmount.recorded_at, CommitmentAmount.id
            )
        ):
            amounts[a.commitment_id].append(a)
        for e in db.scalars(
            select(CommitmentEvent)
            .where(CommitmentEvent.commitment_id.in_(keys))
            .order_by(CommitmentEvent.occurred_at, CommitmentEvent.id)
        ):
            events[e.commitment_id].append(e)
        for o in db.scalars(
            select(CommitmentOccurrence)
            .where(CommitmentOccurrence.commitment_id.in_(keys))
            .order_by(CommitmentOccurrence.due_on)
        ):
            occurrences[o.commitment_id].append(o)
    return [State(r, amounts[r.id], events[r.id], occurrences[r.id]) for r in rows]


@dataclass(frozen=True)
class Outdated:
    """Dépense créée avec un montant remplacé depuis (RG-15)."""

    due_on: date
    amount_xaf: Decimal
    expected_xaf: Decimal
    paid: bool
    # Une correction attend déjà le Président : la finance n'a plus rien à faire.
    correcting: bool


def outdated_expenses(db: Session, items: list[State]) -> dict[uuid.UUID, list[Outdated]]:
    """Par engagement, les dépenses à revoir par la finance. Lecture seule : rien n'est modifié."""
    ids = [o.expense_id for state in items for o in state.occurrences]
    found: dict[uuid.UUID, list[Outdated]] = defaultdict(list)
    if not ids:
        return found
    corrections = corrections_of(db, ids)
    charged = {
        row_id: corrected(amount, corrections[row_id])
        for row_id, amount in db.execute(
            select(Expense.id, Expense.amount_xaf).where(Expense.id.in_(ids))
        )
    }
    stopped = set(
        db.scalars(
            select(ExpenseEvent.expense_id).where(
                ExpenseEvent.expense_id.in_(ids),
                ExpenseEvent.kind.in_(("rejected", "cancelled")),
            )
        )
    )
    settled = {
        expense_id: kind
        for expense_id, kind in db.execute(
            select(ExpensePayment.expense_id, ExpensePayment.kind).where(
                ExpensePayment.expense_id.in_(ids)
            )
        )
    }
    for state in items:
        for o in state.occurrences:
            payment = settled.get(o.expense_id)
            closed = o.expense_id in stopped or payment == "cancelled"
            amount = charged[o.expense_id]
            expected = state.amount_at(o.due_on)
            if expected is not None and policy.is_outdated(amount, state.dated, o.due_on, closed):
                found[state.commitment.id].append(
                    Outdated(
                        o.due_on,
                        amount,
                        expected,
                        paid=payment == "paid",
                        correcting=any(c.decided is None for c in corrections[o.expense_id]),
                    )
                )
    return found


def generate_expenses(
    engine: Engine, sender: MailSender, at: datetime, *, lead_days: int, settings: object
) -> int:
    """Worker : crée la dépense de chaque échéance dans les `lead_days` jours (circuit 5.3).
    Sans montant en vigueur à la date, rien n'est créé (jamais de montant deviné)."""
    created = 0
    today = local_day(at)
    limit = threshold(settings)
    with Session(engine) as db, db.begin():
        for state in states(db):
            c = state.commitment
            done = {o.due_on for o in state.occurrences}
            dues = policy.to_generate(
                c.first_due_on,
                policy.Periodicity(c.periodicity),
                today,
                lead_days,
                done,
                state.status,
            )
            for due in dues:
                amount = state.amount_at(due)
                if amount is None:
                    logger.warning("Engagement sans montant en vigueur : échéance non générée")
                    continue
                expense = Expense(
                    department_id=c.department_id,
                    category_id=c.category_id,
                    amount_original=amount,
                    currency="XAF",
                    amount_xaf=amount,
                    spent_on=min(today, due),
                    due_on=due,
                    description=c.name,
                    rationale=c.rationale,
                    paid_by="company",
                    author_id=c.referent_id,
                    submitted_at=at,
                    over_budget=over_budget(
                        db, c.department_id, [(min(today, due), amount)], at, settings
                    ),
                )
                db.add(expense)
                db.flush()
                db.add(
                    CommitmentOccurrence(
                        commitment_id=c.id, due_on=due, expense_id=expense.id, created_at=at
                    )
                )
                record_event(
                    db,
                    category=Category.BUSINESS,
                    action="commitment.expense_generated",
                    actor_id=None,
                    resource_type="expense",
                    resource_id=expense.id,
                    occurred_at=at,
                    after={"commitment_id": c.id},
                    chain=CHAIN,
                )
                db.flush()
                circuit = circuit_for(db, c.department_id, at)
                current = as_policy(expense, events_of(db, [expense.id])[expense.id])
                waiting = expense_policy.expected(current, circuit, limit)
                if waiting:
                    notify(db, sender, waiting, NotificationTitle.EXPENSE_TO_VALIDATE)
                elif waiting is not None:
                    notify(
                        db,
                        sender,
                        circuit.presidents | circuit.finance,
                        NotificationTitle.EXPENSE_BLOCKED,
                    )
                created += 1
    return created


def ask_still_useful(engine: Engine, sender: MailSender, at: datetime) -> int:
    """Worker : « Toujours utile ? » au référent, une fois par date limite de résiliation."""
    sent = 0
    with Session(engine) as db, db.begin():
        reminded = {(r.commitment_id, r.deadline) for r in db.scalars(select(CommitmentReminder))}
        for state in states(db):
            deadline = state.pending_deadline(local_day(at))
            c = state.commitment
            if deadline is None or (c.id, deadline) in reminded:
                continue
            db.add(CommitmentReminder(commitment_id=c.id, deadline=deadline, sent_at=at))
            notify(db, sender, {c.referent_id}, NotificationTitle.COMMITMENT_STILL_USEFUL)
            sent += 1
    return sent
