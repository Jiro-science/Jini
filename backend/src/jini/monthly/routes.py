"""Rapport mensuel : route (SPEC §6.C, §4.5).

`GET /api/monthly-report?month=AAAA-MM` : dépenses approuvées (mois de rattachement) et recettes
du mois, par catégorie, l'évolution sur douze mois, et le statut : **provisoire** tant que le mois
est ouvert, **définitif** après sa clôture. Pour les associés (totaux et catégories), les
fondateurs, le Président et la finance (en plus : par pôle et décisions du mois).
"""

from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.company_settings.service import current
from jini.db.session import db_session
from jini.decisions.models import Decision
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.monthly.service import months
from jini.policies import closing

router = APIRouter(tags=["monthly"])
DB = Annotated[Session, Depends(db_session, scope="function")]


class Amount(BaseModel):
    label: str
    amount_xaf: Decimal


class Point(BaseModel):
    month: date
    expenses_xaf: Decimal
    revenues_xaf: Decimal


class MonthlyReport(BaseModel):
    month: date
    status: str  # « provisional » ou « final »
    closes_on: date
    first_open: date
    expenses_xaf: Decimal
    revenues_xaf: Decimal
    expenses_by_category: list[Amount]
    revenues_by_category: list[Amount]
    # Détail réservé aux fondateurs, au Président et à la finance (vide pour un associé).
    expenses_by_department: list[Amount]
    decisions: list[str]
    series: list[Point]
    detail: bool


def _sorted(totals: dict[str, Decimal]) -> list[Amount]:
    return [Amount(label=k, amount_xaf=v) for k, v in sorted(totals.items(), key=lambda i: -i[1])]


@router.get("/monthly-report", response_model=MonthlyReport)
def monthly_report(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.MONTHLY_REPORT_READ)],
    db: DB,
    month: Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")] = None,
) -> MonthlyReport:
    instant = now(request)
    settings = current(request, db)
    lag = int(settings.closing_lag_months)
    today = instant.date()
    if month is None:
        chosen = closing.add_months(closing.month_start(today), -1)
    else:
        year, number = (int(part) for part in month.split("-"))
        chosen = date(year, number, 1)
    if chosen > closing.month_start(today):
        raise HTTPException(
            status_code=422,
            detail={"code": "month_in_future", "message": "Mois à venir : pas de rapport."},
        )
    permissions = effective_permissions(
        roles_of(db, session.user_id, instant), session.amr, session.passkey_count
    )
    detail = Permission.EXPENSES_READ_ALL in permissions
    totals = months(db, instant, settings, lag)
    entry = totals.get(chosen)
    series = []
    for offset in range(-11, 1):
        point = closing.add_months(chosen, offset)
        found = totals.get(point)
        series.append(
            Point(
                month=point,
                expenses_xaf=found.expenses_xaf if found else Decimal(0),
                revenues_xaf=found.revenues_xaf if found else Decimal(0),
            )
        )
    decisions: list[str] = []
    if Permission.DECISIONS_READ in permissions:
        decisions = list(
            db.scalars(
                select(Decision.title)
                .where(
                    Decision.decided_on >= chosen,
                    Decision.decided_on < closing.add_months(chosen, 1),
                )
                .order_by(Decision.decided_on)
            )
        )
    return MonthlyReport(
        month=chosen,
        status="final" if closing.is_closed(chosen, today, lag) else "provisional",
        closes_on=closing.closes_on(chosen, lag),
        first_open=closing.first_open(today, lag),
        expenses_xaf=entry.expenses_xaf if entry else Decimal(0),
        revenues_xaf=entry.revenues_xaf if entry else Decimal(0),
        expenses_by_category=_sorted(entry.by_category) if entry else [],
        revenues_by_category=_sorted(entry.revenues_by_category) if entry else [],
        expenses_by_department=_sorted(entry.by_department) if entry and detail else [],
        decisions=decisions,
        series=series,
        detail=detail,
    )
