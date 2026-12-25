"""Budgets : budget en vigueur et réel du mois par pôle ; alertes à 80 % et au dépassement."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from jini.budgets.models import BudgetAlert, DepartmentBudget
from jini.capital.notify import notify
from jini.capital.service import holders
from jini.dates import local_day
from jini.expense_requests.service import reserved
from jini.expenses.models import Expense
from jini.expenses.service import (
    as_policy,
    circuits_for,
    corrected,
    corrections_of,
    events_of,
    heads_of,
    payments_of,
    threshold,
)
from jini.mail import MailSender, NotificationTitle
from jini.organisation.models import Department
from jini.policies import budgets as policy
from jini.policies import expense_requests as request_policy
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
    # Demandes accordées, pas encore dépensées (RG-64).
    engaged_xaf: Decimal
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


APPROVED = frozenset({expense_policy.ExpenseStatus.APPROVED})
# Approuvées ou en attente : tout ce qui n'est ni refusé ni annulé.
SUBMITTED = APPROVED | {
    expense_policy.ExpenseStatus.SUBMITTED,
    expense_policy.ExpenseStatus.PARTIALLY_APPROVED,
    expense_policy.ExpenseStatus.BLOCKED,
}


def approved_between(
    db: Session,
    start: date,
    end: date,
    at: datetime,
    settings: object,
    *,
    department_id: uuid.UUID | None = None,
    counted: frozenset[expense_policy.ExpenseStatus] = APPROVED,
) -> list[Spent]:
    """Dépenses approuvées datées de `start` (compris) à `end` (exclu), corrections comprises. Le
    versement annulé d'une demande n'y est plus : la demande le réserve à nouveau."""
    query = select(Expense).where(Expense.spent_on >= start, Expense.spent_on < end)
    if department_id is not None:
        query = query.where(Expense.department_id == department_id)
    rows = list(db.scalars(query.order_by(Expense.spent_on)))
    events = events_of(db, [r.id for r in rows])
    corrections = corrections_of(db, [r.id for r in rows])
    payments = payments_of(db, [r.id for r in rows if r.request_id])
    limit = threshold(settings)
    circuits = circuits_for(db, {r.department_id for r in rows}, at)
    found = []
    for row in rows:
        state = expense_policy.status(
            as_policy(row, events[row.id]), circuits[row.department_id], limit
        )
        payment = payments.get(row.id)
        if state in counted and not (payment and payment.kind == "cancelled"):
            amount = corrected(row.amount_xaf, corrections[row.id])
            found.append(Spent(row.department_id, row.spent_on, amount))
    return found


def lines(db: Session, month: date, at: datetime, settings: object) -> list[Line]:
    budgets = budgets_of(db, month)
    days: dict[uuid.UUID, dict[date, Decimal]] = {}
    for spent in approved_between(db, month, next_month(month), at, settings):
        own = days.setdefault(spent.department_id, {})
        own[spent.day] = own.get(spent.day, Decimal(0)) + spent.amount_xaf
    engaged: dict[uuid.UUID, Decimal] = {}
    for item in reserved(db, at, settings)[0]:
        if first_day(item.day) == month:
            engaged[item.department_id] = (
                engaged.get(item.department_id, Decimal(0)) + item.amount_xaf
            )
    result = []
    for department in db.scalars(select(Department).order_by(Department.name)):
        if not department.active and department.id not in budgets:
            continue
        own = days.get(department.id, {})
        used = sum(own.values(), Decimal(0))
        kept = engaged.get(department.id, Decimal(0))
        budget = budgets.get(department.id)
        result.append(
            Line(
                department.id,
                department.name,
                budget,
                used,
                kept,
                policy.level(used + kept, budget),
                own,
            )
        )
    return result


@dataclass(frozen=True)
class Room:
    """Budget d'un pôle un mois donné, et ce qui y compte déjà : dépensé, engagé, en attente."""

    budget_xaf: Decimal | None
    counted_xaf: Decimal


def room(
    db: Session, department_id: uuid.UUID, month: date, at: datetime, settings: object
) -> Room:
    budget = budgets_of(db, month).get(department_id)
    if budget is None:
        return Room(None, Decimal(0))
    spent = approved_between(
        db,
        month,
        next_month(month),
        at,
        settings,
        department_id=department_id,
        counted=SUBMITTED,
    )
    kept = [
        item.amount_xaf
        for items in reserved(db, at, settings)
        for item in items
        if item.department_id == department_id and first_day(item.day) == month
    ]
    return Room(budget, sum((s.amount_xaf for s in spent), Decimal(0)) + sum(kept, Decimal(0)))


def over_budget(
    db: Session,
    department_id: uuid.UUID,
    plan: list[tuple[date, Decimal]],
    at: datetime,
    settings: object,
) -> bool:
    """Ce qu'on saisit fait-il dépasser le budget d'un des mois concernés ? (RG-61)

    Constaté à la saisie et gardé : une validation en cours ne change pas de circuit. Ce qui attend
    encore un accord compte aussi, sinon plusieurs saisies passeraient chacune sous la limite ; le
    verrou, gardé jusqu'à la fin de la transaction, fait se suivre les saisies d'un même pôle."""
    months: dict[date, Decimal] = {}
    for day, amount in plan:
        month = first_day(day)
        months[month] = months.get(month, Decimal(0)) + amount
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.budget.{department_id}"},
    )
    for month, amount in months.items():
        found = room(db, department_id, month, at, settings)
        if request_policy.exceeds(found.budget_xaf, found.counted_xaf, amount):
            return True
    return False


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
