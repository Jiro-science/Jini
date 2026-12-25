"""Rapport mensuel (SPEC §6.C, §4.5) : dépenses approuvées par mois de rattachement, recettes,
statut provisoire ou définitif, et avis du 1er du mois.

Une dépense approuvée compte dans son mois de rattachement (`policies.closing`) : le sien s'il
était ouvert à l'approbation, sinon le premier mois ouvert. Une correction compte dans le même
mois, ou dans le premier mois ouvert s'il est clos (il ne bouge plus). Les recettes comptent dans
leur mois.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from jini.capital.models import Shareholder
from jini.capital.notify import notify
from jini.capital.service import holders
from jini.dates import local_day
from jini.expenses.models import Expense, ExpenseCategory
from jini.expenses.service import (
    as_policy,
    circuits_for,
    corrections_of,
    events_of,
    payments_of,
    threshold,
)
from jini.mail import JiniPath, MailSender, NotificationTitle
from jini.monthly.models import MonthlyReportNotice
from jini.organisation.models import Department
from jini.policies import closing
from jini.policies import expenses as expense_policy
from jini.revenues.models import Revenue

REPORT_PATH = JiniPath("/rapport-mensuel")


@dataclass
class Month:
    expenses_xaf: Decimal = Decimal(0)
    revenues_xaf: Decimal = Decimal(0)
    by_category: dict[str, Decimal] = field(default_factory=dict)
    by_department: dict[str, Decimal] = field(default_factory=dict)
    revenues_by_category: dict[str, Decimal] = field(default_factory=dict)
    # Dépenses de chaque jour du mois ; une recette se saisit au mois, sans jour.
    days: dict[date, Decimal] = field(default_factory=dict)


def _day(month: date, *candidates: date) -> date:
    """Jour du mois où compte un montant : sa date, sinon celle du geste qui l'y rattache."""
    return next((day for day in candidates if closing.month_start(day) == month), month)


def _add[K](totals: dict[K, Decimal], key: K, amount: Decimal) -> None:
    totals[key] = totals.get(key, Decimal(0)) + amount


def months(db: Session, at: datetime, settings: object, lag: int) -> dict[date, Month]:
    """Totaux de chaque mois, dépenses rattachées selon la clôture."""
    result: dict[date, Month] = {}
    rows = list(db.scalars(select(Expense)))
    events = events_of(db, [r.id for r in rows])
    corrections = corrections_of(db, [r.id for r in rows])
    # Versement d'une demande, annulé avant d'être payé : rien n'est sorti.
    linked = payments_of(db, [r.id for r in rows if r.request_id])
    dropped = {expense_id for expense_id, p in linked.items() if p.kind == "cancelled"}
    limit = threshold(settings)
    categories = {c.id: c.name for c in db.scalars(select(ExpenseCategory))}
    departments = {d.id: d.name for d in db.scalars(select(Department))}
    circuits = circuits_for(db, {r.department_id for r in rows}, at)
    for row in rows:
        state = expense_policy.status(
            as_policy(row, events[row.id]), circuits[row.department_id], limit
        )
        if state is not expense_policy.ExpenseStatus.APPROVED or row.id in dropped:
            continue
        # Versement d'une demande : accordé avant même d'être saisi.
        granted = row.submitted_at if row.request_id else at
        approved = max(
            (e.occurred_at for e in events[row.id] if e.kind == "approved"), default=granted
        )
        month = closing.accounting_month(row.spent_on, local_day(approved), lag)
        counted = [(month, local_day(approved), row.amount_xaf)] + [
            (
                closing.correction_month(month, local_day(c.counted_at), lag),
                local_day(c.counted_at),
                c.row.difference_xaf,
            )
            for c in corrections[row.id]
            if c.counted_at is not None
        ]
        for when, decided, amount in counted:
            entry = result.setdefault(when, Month())
            entry.expenses_xaf += amount
            _add(entry.days, _day(when, row.spent_on, decided), amount)
            _add(entry.by_category, categories.get(row.category_id, ""), amount)
            _add(entry.by_department, departments.get(row.department_id, ""), amount)
    for revenue in db.scalars(select(Revenue)):
        entry = result.setdefault(closing.month_start(revenue.period), Month())
        entry.revenues_xaf += revenue.amount_xaf
        _add(entry.revenues_by_category, revenue.category, revenue.amount_xaf)
    return result


def recipients(db: Session, at: datetime) -> set[uuid.UUID]:
    """Les associés (tout associé), les fondateurs, le Président et la finance."""
    role_holders = holders(db, at)
    users = set(db.scalars(select(Shareholder.user_id)))
    return users | role_holders.founders | role_holders.presidents | role_holders.finance


def announce(engine: Engine, sender: MailSender, at: datetime) -> int:
    """Worker : le 1er du mois, un avis (lien seulement) annonce le rapport du mois écoulé."""
    if at.day != 1:
        return 0
    month = closing.add_months(closing.month_start(local_day(at)), -1)
    with Session(engine) as db, db.begin():
        done = db.scalar(select(MonthlyReportNotice.id).where(MonthlyReportNotice.month == month))
        if done is not None:
            return 0
        db.add(MonthlyReportNotice(month=month, sent_at=at))
        db.flush()
        return notify(
            db, sender, recipients(db, at), NotificationTitle.MONTHLY_REPORT, path=REPORT_PATH
        )
