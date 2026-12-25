"""Budgets mensuels par pôle (SPEC §6.C) : comparaison budget / réel, saisie avec pourquoi.

- La finance et le Président fixent les budgets (choix prudent, journal #83) ; un nouveau budget
  pour le même pôle et le même mois remplace le précédent sans l'effacer.
- Lecture : finance, Président et fondateurs tous les pôles ; un responsable, ses pôles.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.budgets.models import DepartmentBudget
from jini.budgets.service import first_day, history, lines
from jini.company_settings.service import current as current_settings
from jini.dates import EntryDate, local_day
from jini.db.session import db_session
from jini.expenses.service import CHAIN, departments_of, heads_of
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.organisation.models import Department

router = APIRouter(tags=["budgets"])
DB = Annotated[Session, Depends(db_session, scope="function")]


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


class DayOut(BaseModel):
    day: date
    amount_xaf: Decimal


class BudgetLineOut(BaseModel):
    department_id: uuid.UUID
    department: str
    budget_xaf: Decimal | None
    spent_xaf: Decimal
    engaged_xaf: Decimal
    level: str
    days: list[DayOut]


class BudgetView(BaseModel):
    month: date
    lines: list[BudgetLineOut]
    can_manage: bool


class PastOut(BaseModel):
    month: date
    department_id: uuid.UUID
    department: str
    budget_xaf: Decimal | None
    spent_xaf: Decimal


class HistoryView(BaseModel):
    lines: list[PastOut]


class BudgetIn(BaseModel):
    department_id: uuid.UUID
    month: EntryDate
    amount_xaf: Decimal = Field(ge=0, max_digits=18, decimal_places=0)
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("pourquoi trop court")
        return value


def _own(
    db: Session, request: Request, session: CurrentSession
) -> tuple[frozenset[Permission], set[uuid.UUID] | None]:
    """Droits de la personne, et ses pôles si elle ne voit pas tous les budgets (sinon None)."""
    instant = now(request)
    permissions = effective_permissions(
        roles_of(db, session.user_id, instant), session.amr, session.passkey_count
    )
    if Permission.BUDGETS_READ_ALL in permissions:
        return permissions, None
    return permissions, {
        d
        for d in departments_of(db, session.user_id, instant)
        if session.user_id in heads_of(db, d, instant)
    }


@router.get("/budgets", response_model=BudgetView)
def view(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.BUDGETS_READ)],
    db: DB,
    month: Annotated[EntryDate | None, Query()] = None,
) -> BudgetView:
    instant = now(request)
    chosen = first_day(month or local_day(instant))
    permissions, own = _own(db, request, session)
    found = [
        line
        for line in lines(db, chosen, instant, current_settings(request, db))
        if own is None or line.department_id in own
    ]
    return BudgetView(
        month=chosen,
        lines=[
            BudgetLineOut(
                department_id=line.department_id,
                department=line.department,
                budget_xaf=line.budget_xaf,
                spent_xaf=line.spent_xaf,
                engaged_xaf=line.engaged_xaf,
                level=line.level.value,
                days=[DayOut(day=d, amount_xaf=a) for d, a in sorted(line.days.items())],
            )
            for line in found
        ],
        can_manage=Permission.BUDGETS_MANAGE in permissions,
    )


@router.get("/budgets/history", response_model=HistoryView)
def past(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.BUDGETS_READ)],
    db: DB,
) -> HistoryView:
    """Tous les mois, du premier budget saisi au mois en cours, dans le même périmètre."""
    instant = now(request)
    _, own = _own(db, request, session)
    found = history(db, first_day(local_day(instant)), instant, current_settings(request, db))
    return HistoryView(
        lines=[
            PastOut(
                month=p.month,
                department_id=p.department_id,
                department=p.department,
                budget_xaf=p.budget_xaf,
                spent_xaf=p.spent_xaf,
            )
            for p in found
            if own is None or p.department_id in own
        ]
    )


@router.post("/budgets", response_model=BudgetView, status_code=201)
def record(
    request: Request,
    body: BudgetIn,
    session: Annotated[CurrentSession, requires(Permission.BUDGETS_MANAGE, csrf=True)],
    db: DB,
) -> BudgetView:
    instant = now(request)
    department = db.get(Department, body.department_id)
    if department is None or not department.active:
        raise _refused(422, "department_not_found", "Pôle introuvable.")
    row = DepartmentBudget(
        department_id=body.department_id,
        month=first_day(body.month),
        amount_xaf=body.amount_xaf,
        rationale=body.rationale,
        recorded_by=session.user_id,
        recorded_at=instant,
    )
    db.add(row)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="budget.recorded",
        actor_id=session.user_id,
        resource_type="department_budget",
        resource_id=row.id,
        occurred_at=instant,
        after={"department_id": row.department_id},
        rationale=body.rationale,
        chain=CHAIN,
    )
    db.commit()
    return view(request, session, db, row.month)
