"""Fiche par associé (SPEC §6.B, D41) : capital souscrit, libéré, reste à libérer avec
échéance, part actuelle, mouvements, programmes financés, prêts à l'entreprise.

- Sans `shareholder_id` : sa propre fiche. Avec : la fiche d'un autre, réservée à qui voit tout
  le capital (`capital.read`) ; pour les autres, une fiche d'autrui reste introuvable (404).
- Tout est calculé à partir des mouvements effectifs (RG-06) ; un mouvement en cours apparaît
  avec son statut, sans compter dans la part.
"""

import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.capital.models import CapitalMovement, Shareholder
from jini.capital.program_models import FundingRound, InvestmentProgram
from jini.capital.service import current_status, events_of, objection_period, positions
from jini.db.session import db_session
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.loans.models import CompanyLoan, LoanRepayment
from jini.organisation.models import PersonProfile
from jini.policies import loans as loan_policy
from jini.policies.capital import MovementStatus
from jini.statutes.service import objection_days

router = APIRouter(tags=["capital"])
DB = Annotated[Session, Depends(db_session, scope="function")]
NOT_FOUND = {"code": "shareholder_not_found", "message": "Associé introuvable."}


class SubscriptionLine(BaseModel):
    id: uuid.UUID
    occurred_on: date
    shares: int
    unit_price: Decimal | None
    subscribed_xaf: Decimal
    paid_xaf: Decimal
    remaining_xaf: Decimal
    due_date: date | None
    status: str
    funding_round: str | None


class MovementLine(BaseModel):
    id: uuid.UUID
    type: str
    occurred_on: date
    shares: int
    amount_xaf: Decimal
    status: str
    # Cession : actions perdues par cet associé (cédant).
    outgoing: bool


class ProgramShare(BaseModel):
    program: str
    paid_xaf: Decimal


class LoanLine(BaseModel):
    id: uuid.UUID
    granted_on: date
    amount_xaf: Decimal
    outstanding_xaf: Decimal


class Sheet(BaseModel):
    shareholder_id: uuid.UUID
    name: str
    kind: str
    mine: bool
    shares: int
    total_shares: int
    # Part du capital, en pour cent, arrondie à deux décimales.
    percent: Decimal
    subscribed_xaf: Decimal
    paid_xaf: Decimal
    remaining_xaf: Decimal
    next_due: date | None
    subscriptions: list[SubscriptionLine]
    movements: list[MovementLine]
    programs: list[ProgramShare]
    loans: list[LoanLine]


@router.get("/capital/sheet", response_model=Sheet)
def sheet(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN)],
    db: DB,
    shareholder_id: Annotated[uuid.UUID | None, Query()] = None,
) -> Sheet:
    instant = now(request)
    period = objection_period(objection_days(db, request.app.state.settings))
    everything = Permission.CAPITAL_READ in effective_permissions(
        roles_of(db, session.user_id, instant), session.amr, session.passkey_count
    )
    if shareholder_id is None:
        holder = db.scalar(select(Shareholder).where(Shareholder.user_id == session.user_id))
    else:
        holder = db.get(Shareholder, shareholder_id)
        if holder is not None and holder.user_id != session.user_id and not everything:
            holder = None  # fiche d'autrui : introuvable, sans dire si elle existe
    if holder is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)

    rows = list(db.scalars(select(CapitalMovement).order_by(CapitalMovement.occurred_on)))
    events = events_of(db, [r.id for r in rows])
    statuses = {r.id: current_status(r, events[r.id], instant, period) for r in rows}
    lines = positions(rows, statuses)
    total = sum(max(p.shares, 0) for p in lines.values())
    own = lines.get(holder.id)
    shares = own.shares if own else 0
    effective = MovementStatus.EFFECTIVE

    rounds = {r.id: r for r in db.scalars(select(FundingRound))}
    programs = {p.id: p.name for p in db.scalars(select(InvestmentProgram))}
    paid_by_subscription: dict[uuid.UUID, Decimal] = {}
    for row in rows:
        if row.type == "capital_payment" and row.subscription_id and statuses[row.id] is effective:
            paid_by_subscription[row.subscription_id] = (
                paid_by_subscription.get(row.subscription_id, Decimal(0)) + row.amount_xaf
            )
    subscriptions = []
    funded: dict[str, Decimal] = {}
    for row in rows:
        if row.type != "subscription" or row.shareholder_id != holder.id:
            continue
        paid = paid_by_subscription.get(row.id, Decimal(0))
        funding = rounds.get(row.funding_round_id) if row.funding_round_id else None
        subscriptions.append(
            SubscriptionLine(
                id=row.id,
                occurred_on=row.occurred_on,
                shares=row.shares,
                unit_price=row.unit_price,
                subscribed_xaf=row.amount_xaf,
                paid_xaf=paid,
                remaining_xaf=max(row.amount_xaf - paid, Decimal(0)),
                due_date=row.due_date,
                status=statuses[row.id].value,
                funding_round=funding.name if funding else None,
            )
        )
        if funding and funding.program_id and paid:
            label = programs.get(funding.program_id, "")
            funded[label] = funded.get(label, Decimal(0)) + paid

    loans = []
    for loan in db.scalars(select(CompanyLoan).where(CompanyLoan.shareholder_id == holder.id)):
        made = [
            loan_policy.Repayment(r.kind, r.amount_xaf)
            for r in db.scalars(select(LoanRepayment).where(LoanRepayment.loan_id == loan.id))
        ]
        loans.append(
            LoanLine(
                id=loan.id,
                granted_on=loan.granted_on,
                amount_xaf=loan.amount_xaf,
                outstanding_xaf=loan_policy.outstanding(loan.amount_xaf, made),
            )
        )

    name = db.execute(
        select(PersonProfile.given_name, PersonProfile.family_name).where(
            PersonProfile.user_id == holder.user_id
        )
    ).first()
    percent = (
        (Decimal(shares) * 100 / Decimal(total)).quantize(Decimal("0.01"), ROUND_HALF_UP)
        if total
        else Decimal(0)
    )
    return Sheet(
        shareholder_id=holder.id,
        name=f"{name[0]} {name[1]}" if name else "",
        kind=holder.kind,
        mine=holder.user_id == session.user_id,
        shares=shares,
        total_shares=total,
        percent=percent,
        subscribed_xaf=own.subscribed_xaf if own else Decimal(0),
        paid_xaf=own.paid_xaf if own else Decimal(0),
        remaining_xaf=own.remaining_xaf if own else Decimal(0),
        next_due=own.next_due if own else None,
        subscriptions=subscriptions,
        movements=[
            MovementLine(
                id=row.id,
                type=row.type,
                occurred_on=row.occurred_on,
                shares=row.shares,
                amount_xaf=row.amount_xaf,
                status=statuses[row.id].value,
                outgoing=row.from_shareholder_id == holder.id,
            )
            for row in rows
            if holder.id in (row.shareholder_id, row.from_shareholder_id)
        ],
        programs=[ProgramShare(program=k, paid_xaf=v) for k, v in sorted(funded.items())],
        loans=loans,
    )
