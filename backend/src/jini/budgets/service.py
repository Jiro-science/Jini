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
from jini.dates import local_day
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
    # Dépensé chaque jour du mois (jours sans dépense absents).
    days: dict[date, Decimal]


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


@dataclass(frozen=True)
class Spent:
    department_id: uuid.UUID
    day: date
    amount_xaf: Decimal


def approved_between(
    db: Session, start: date, end: date, at: datetime, settings: object
) -> list[Spent]:
    """Dépenses approuvées datées de `start` (compris) à `end` (exclu), corrections comprises."""
    rows = list(
        db.scalars(
            select(Expense)
            .where(Expense.spent_on >= start, Expense.spent_on < end)
            .order_by(Expense.spent_on)
        )
    )
    events = events_of(db, [r.id for r in rows])
    corrections = corrections_of(db, [r.id for r in rows])
    limit = threshold(settings)
    circuits: dict[uuid.UUID, expense_policy.Circuit] = {}
    found = []
    for row in rows:
        if row.department_id not in circuits:
            circuits[row.department_id] = circuit_for(db, row.department_id, at)
        state = expense_policy.status(
            as_policy(row, events[row.id]), circuits[row.department_id], limit
        )
        if state is expense_policy.ExpenseStatus.APPROVED:
            amount = corrected(row.amount_xaf, corrections[row.id])
            found.append(Spent(row.department_id, row.spent_on, amount))
    return found


def lines(db: Session, month: date, at: datetime, settings: object) -> list[Line]:
    budgets = budgets_of(db, month)
    days: dict[uuid.UUID, dict[date, Decimal]] = {}
    for spent in approved_between(db, month, next_month(month), at, settings):
        own = days.setdefault(spent.department_id, {})
        own[spent.day] = own.get(spent.day, Decimal(0)) + spent.amount_xaf
    result = []
    for department in db.scalars(select(Department).order_by(Department.name)):
        if not department.active and department.id not in budgets:
            continue
        own = days.get(department.id, {})
        used = sum(own.values(), Decimal(0))
        budget = budgets.get(department.id)
        result.append(
            Line(department.id, department.name, budget, used, policy.level(used, budget), own)
        )
    return result


# Au plus trois ans d'historique : au-delà, la courbe ne se lit plus.
HISTORY_MONTHS = 36


@dataclass(frozen=True)
class Past:
    month: date
    department_id: uuid.UUID
    department: str
    budget_xaf: Decimal | None
    spent_xaf: Decimal


def history(db: Session, until: date, at: datetime, settings: object) -> list[Past]:
    """Budget et réel de chaque pôle, chaque mois, du premier budget saisi à `until` compris."""
    end = next_month(until)
    budgets: dict[tuple[date, uuid.UUID], Decimal] = {}
    for row in db.scalars(
        select(DepartmentBudget).where(DepartmentBudget.month < end).order_by(DepartmentBudget.seq)
    ):
        budgets[row.month, row.department_id] = row.amount_xaf
    if not budgets:
        return []
    months = [min(month for month, _ in budgets)]
    while months[-1] < until:
        months.append(next_month(months[-1]))
    months = months[-HISTORY_MONTHS:]
    totals: dict[tuple[date, uuid.UUID], Decimal] = {}
    for spent in approved_between(db, months[0], end, at, settings):
        key = (first_day(spent.day), spent.department_id)
        totals[key] = totals.get(key, Decimal(0)) + spent.amount_xaf
    names = list(db.scalars(select(Department).order_by(Department.name)))
    return [
        Past(month, d.id, d.name, budgets.get((month, d.id)), totals.get((month, d.id), Decimal(0)))
        for month in months
        for d in names
        if d.active or (month, d.id) in budgets or (month, d.id) in totals
    ]


def alert_budgets(engine: Engine, sender: MailSender, at: datetime, settings: object) -> int:
    """Worker : alerte au responsable du pôle et à la finance, une fois par niveau et par mois."""
    sent = 0
    month = first_day(local_day(at))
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
