"""Recettes (SPEC §6.C) : chaque mois, la finance saisit chiffre d'affaires, levées et autres.

- `GET /api/revenues` : Président, finance et fondateurs (§3.2) ; liste et totaux par mois.
  L'associé extérieur verra des totaux avec le rapport mensuel (RG-17), pas ici.
- `POST /api/revenues` : la finance. Une correction est une nouvelle écriture liée
  (`corrects_id`) qui dit pourquoi ; elle peut être négative et garde la catégorie d'origine
  (RG-48). Rien ne s'efface (RG-03).
"""

import uuid
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.amounts import Currency, to_xaf
from jini.company_settings.service import current
from jini.dates import MONTH_PATTERN, local_day
from jini.db.session import db_session
from jini.files.models import StoredFile
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.policies import closing
from jini.policies.revenues import may_categorize, may_correct
from jini.revenues.models import Revenue

router = APIRouter(tags=["revenues"])
DB = Annotated[Session, Depends(db_session, scope="function")]


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


class RevenueIn(BaseModel):
    # Mois concerné, au format AAAA-MM.
    period: str = Field(pattern=MONTH_PATTERN)
    category: Literal["sales", "funding_round", "other"]
    amount: Decimal = Field(max_digits=18, decimal_places=2)
    currency: Literal["XAF", "EUR"] = "XAF"
    description: str = Field(max_length=500)
    file_id: uuid.UUID | None = None
    corrects_id: uuid.UUID | None = None

    @field_validator("description")
    @classmethod
    def _text(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("texte trop court")
        return value


class RevenueOut(BaseModel):
    id: uuid.UUID
    period: date
    category: str
    amount_original: Decimal
    currency: str
    amount_xaf: Decimal
    description: str
    has_file: bool
    corrects_id: uuid.UUID | None
    recorded_at: datetime


class MonthTotal(BaseModel):
    period: date
    sales_xaf: Decimal
    funding_round_xaf: Decimal
    other_xaf: Decimal


class RevenueView(BaseModel):
    revenues: list[RevenueOut]
    months: list[MonthTotal]


def _out(row: Revenue) -> RevenueOut:
    return RevenueOut(
        id=row.id,
        period=row.period,
        category=row.category,
        amount_original=row.amount_original,
        currency=row.currency,
        amount_xaf=row.amount_xaf,
        description=row.description,
        has_file=row.file_id is not None,
        corrects_id=row.corrects_id,
        recorded_at=row.recorded_at,
    )


@router.get("/revenues", response_model=RevenueView)
def revenues(
    session: Annotated[CurrentSession, requires(Permission.REVENUES_READ)],
    db: DB,
) -> RevenueView:
    rows = list(db.scalars(select(Revenue).order_by(Revenue.period.desc(), Revenue.recorded_at)))
    totals: dict[date, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for row in rows:
        totals[row.period][row.category] += row.amount_xaf
    months = [
        MonthTotal(
            period=period,
            sales_xaf=values["sales"],
            funding_round_xaf=values["funding_round"],
            other_xaf=values["other"],
        )
        for period, values in sorted(totals.items(), reverse=True)
    ]
    return RevenueView(revenues=[_out(r) for r in rows[:500]], months=months)


def _origin(db: Session, entry: Revenue) -> Revenue:
    while entry.corrects_id is not None:
        entry = db.get_one(Revenue, entry.corrects_id)
    return entry


def _remaining(db: Session, entry: Revenue) -> Decimal:
    """La recette d'origine plus toutes ses corrections, y compris les corrections de corrections
    (RG-45). Le verrou dure la transaction : deux corrections simultanées ne passent pas à deux."""
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.revenue:{entry.id}"},
    )
    family = select(Revenue.id).where(Revenue.id == entry.id).cte("family", recursive=True)
    family = family.union_all(select(Revenue.id).join(family, Revenue.corrects_id == family.c.id))
    total = db.scalar(
        select(func.sum(Revenue.amount_xaf)).where(Revenue.id.in_(select(family.c.id)))
    )
    return total or Decimal(0)


@router.post("/revenues", response_model=RevenueOut, status_code=201)
def record(
    request: Request,
    body: RevenueIn,
    session: Annotated[CurrentSession, requires(Permission.REVENUES_RECORD, csrf=True)],
    db: DB,
) -> RevenueOut:
    instant = now(request)
    year, month = (int(part) for part in body.period.split("-"))
    period = date(year, month, 1)
    if period > local_day(instant):
        raise _refused(
            422, "revenue_in_future", "Une recette ne peut pas porter sur un mois futur."
        )
    if body.amount == 0 or (body.corrects_id is None and body.amount < 0):
        raise _refused(
            422, "amount_invalid", "Montant positif (une correction peut être négative)."
        )
    amount_xaf = to_xaf(body.amount, Currency(body.currency))
    lag = int(current(request, db).closing_lag_months)
    if body.corrects_id is not None:
        original = db.get(Revenue, body.corrects_id)
        if original is None:
            raise _refused(422, "revenue_not_found", "Recette à corriger introuvable.")
        origin = _origin(db, original)
        kept = may_categorize(origin.category, body.category)
        if not kept.allowed:
            raise _refused(422, "revenue_category_fixed", kept.reason or "Refusé.")
        decision = may_correct(_remaining(db, origin), amount_xaf)
        if not decision.allowed:
            raise _refused(422, "revenue_below_zero", decision.reason or "Refusé.")
        # §4.5 : un mois figé ne bouge plus ; la correction porte sur le mois ouvert.
        period = closing.correction_month(original.period, local_day(instant), lag)
    elif closing.entry_month(period, local_day(instant), lag) is None:
        raise _refused(
            422, "month_closed", "Ce mois est clôturé : seule une correction est possible."
        )
    if body.file_id is not None:
        owner = db.scalar(select(StoredFile.uploaded_by).where(StoredFile.id == body.file_id))
        if owner != session.user_id:
            raise _refused(422, "file_not_found", "Justificatif introuvable.")
    row = Revenue(
        period=period,
        category=body.category,
        amount_original=body.amount,
        currency=body.currency,
        amount_xaf=amount_xaf,
        description=body.description,
        file_id=body.file_id,
        corrects_id=body.corrects_id,
        recorded_by=session.user_id,
        recorded_at=instant,
    )
    db.add(row)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="revenue.corrected" if body.corrects_id else "revenue.recorded",
        actor_id=session.user_id,
        resource_type="revenue",
        resource_id=row.id,
        occurred_at=instant,
        after={"corrects_id": row.corrects_id},
        rationale=row.description if body.corrects_id else None,
        context=Context(
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        ),
    )
    return _out(row)
