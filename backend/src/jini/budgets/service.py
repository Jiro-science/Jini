"""Budgets : budget en vigueur et réel du mois par pôle ; alertes à 80 % et au dépassement."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from jini.budgets.models import BudgetAlert, DepartmentBudget
from jini.capital.notify import notify
from jini.capital.service import holders
from jini.expenses.models import Expense
from jini.expenses.service import (
    as_policy,
    circuit_for,
    corrected,
    corrections_of,
    events_of,
    heads_of,
    threshold,
)
from jini.mail import MailSender, NotificationTitle
from jini.organisation.models import Department
from jini.policies import budgets as policy
from jini.policies import expenses as expense_policy


def first_day(day: date) -> date:
    return day.replace(day=1)


def next_month(month: date) -> date:
    return date(month.year + month.month // 12, month.month % 12 + 1, 1)


@dataclass
class Line:
    department_id: uuid.UUID
    department: str
    budget_xaf: Decimal | None
    spent_xaf: Decimal
    level: policy.BudgetLevel


def budgets_of(db: Session, month: date) -> dict[uuid.UUID, Decimal]:
    """Dernier budget saisi pour chaque pôle, ce mois-là."""
    found: dict[uuid.UUID, Decimal] = {}
    for row in db.scalars(
        select(DepartmentBudget)
        .where(DepartmentBudget.month == month)
        .order_by(DepartmentBudget.seq)
    ):
        found[row.department_id] = row.amount_xaf
    return found


def spent_of(db: Session, month: date, at: datetime, settings: object) -> dict[uuid.UUID, Decimal]:
    """Dépenses approuvées du mois (date de la dépense), corrections comprises, par pôle."""
    rows = list(
        db.scalars(
            select(Expense).where(Expense.spent_on >= month, Expense.spent_on < next_month(month))
        )
    )
    events = events_of(db, [r.id for r in rows])
    corrections = corrections_of(db, [r.id for r in rows])
    limit = threshold(settings)
    circuits: dict[uuid.UUID, expense_policy.Circuit] = {}
    totals: dict[uuid.UUID, Decimal] = {}
    for row in rows:
        if row.department_id not in circuits:
            circuits[row.department_id] = circuit_for(db, row.department_id, at)
        state = expense_policy.status(
            as_policy(row, events[row.id]), circuits[row.department_id], limit
        )
        if state is expense_policy.ExpenseStatus.APPROVED:
            amount = corrected(row.amount_xaf, corrections[row.id])
            totals[row.department_id] = totals.get(row.department_id, Decimal(0)) + amount
    return totals


def lines(db: Session, month: date, at: datetime, settings: object) -> list[Line]:
    budgets = budgets_of(db, month)
    spent = spent_of(db, month, at, settings)
    result = []
    for department in db.scalars(select(Department).order_by(Department.name)):
        if not department.active and department.id not in budgets:
            continue
        used = spent.get(department.id, Decimal(0))
        budget = budgets.get(department.id)
        result.append(
            Line(department.id, department.name, budget, used, policy.level(used, budget))
        )
    return result


def alert_budgets(engine: Engine, sender: MailSender, at: datetime, settings: object) -> int:
    """Worker : alerte au responsable du pôle et à la finance, une fois par niveau et par mois."""
    sent = 0
    month = first_day(at.date())
    with Session(engine) as db, db.begin():
        done = {
            (a.department_id, a.level)
            for a in db.scalars(select(BudgetAlert).where(BudgetAlert.month == month))
        }
        finance = holders(db, at).finance
        for line in lines(db, month, at, settings):
            if line.level not in (policy.BudgetLevel.WARNING, policy.BudgetLevel.OVER):
                continue
            if (line.department_id, line.level.value) in done:
                continue
            db.add(
                BudgetAlert(
                    department_id=line.department_id,
                    month=month,
                    level=line.level.value,
                    sent_at=at,
                )
            )
            title = (
                NotificationTitle.BUDGET_OVER
                if line.level is policy.BudgetLevel.OVER
                else NotificationTitle.BUDGET_WARNING
            )
            notify(db, sender, heads_of(db, line.department_id, at) | finance, title)
            sent += 1
    return sent
