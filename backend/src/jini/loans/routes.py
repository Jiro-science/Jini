"""Prêts à l'entreprise (SPEC §6.B) : liste, enregistrement, remboursements.

- La finance enregistre prêts et remboursements, avec pourquoi (choix prudent, journal #83) ;
  finance, Président et fondateurs voient tout ; un associé prêteur voit ses propres prêts.
- Ajout seul ; un remboursement de capital au-delà du restant dû est refusé (policies.loans).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.capital.amounts import Currency, to_xaf
from jini.capital.models import Shareholder
from jini.capital.service import CHAIN
from jini.db.session import db_session
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.loans.models import CompanyLoan, LoanRepayment
from jini.organisation.models import PersonProfile
from jini.policies import loans as policy

router = APIRouter(tags=["loans"])
DB = Annotated[Session, Depends(db_session)]
NOT_FOUND = {"code": "loan_not_found", "message": "Prêt introuvable."}


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _why(value: str) -> str:
    value = " ".join(value.split())
    if len(value) < 3:
        raise ValueError("pourquoi trop court")
    return value


class LoanIn(BaseModel):
    lender_kind: Literal["shareholder", "third_party"]
    shareholder_id: uuid.UUID | None = None
    lender_name: str | None = Field(default=None, max_length=140)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    currency: Literal["XAF", "EUR"] = "XAF"
    granted_on: date
    maturity_on: date | None = None
    monthly_interest_rate: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=4)
    conditions: str | None = Field(default=None, max_length=1000)
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _why(value)

    @model_validator(mode="after")
    def _lender(self) -> "LoanIn":
        if self.lender_kind == "shareholder":
            if self.shareholder_id is None or self.lender_name:
                raise ValueError("prêt d'associé : l'associé seul")
        else:
            name = " ".join((self.lender_name or "").split())
            if len(name) < 3 or self.shareholder_id is not None:
                raise ValueError("prêt d'un tiers : son nom seul")
            self.lender_name = name
        if self.maturity_on and self.maturity_on < self.granted_on:
            raise ValueError("échéance avant la date du prêt")
        return self


class RepaymentIn(BaseModel):
    kind: Literal["principal", "interest"]
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    currency: Literal["XAF", "EUR"] = "XAF"
    paid_on: date
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _why(value)


class RepaymentOut(BaseModel):
    kind: str
    amount_xaf: Decimal
    paid_on: date


class LoanOut(BaseModel):
    id: uuid.UUID
    lender_kind: str
    lender: str
    mine: bool
    amount_xaf: Decimal
    currency: str
    amount_original: Decimal
    granted_on: date
    maturity_on: date | None
    monthly_interest_rate: Decimal | None
    conditions: str | None
    rationale: str
    outstanding_xaf: Decimal
    interest_paid_xaf: Decimal
    repayments: list[RepaymentOut]


class Lender(BaseModel):
    shareholder_id: uuid.UUID
    name: str


class LoanView(BaseModel):
    loans: list[LoanOut]
    can_manage: bool
    shareholders: list[Lender]


def _shareholder_names(db: Session) -> dict[uuid.UUID, tuple[str, uuid.UUID]]:
    return {
        sid: (f"{given} {family}", uid)
        for sid, uid, given, family in db.execute(
            select(
                Shareholder.id,
                Shareholder.user_id,
                PersonProfile.given_name,
                PersonProfile.family_name,
            ).join(PersonProfile, PersonProfile.user_id == Shareholder.user_id)
        )
    }


def _out(db: Session, rows: list[CompanyLoan], viewer: uuid.UUID) -> list[LoanOut]:
    names = _shareholder_names(db)
    paid: dict[uuid.UUID, list[LoanRepayment]] = {r.id: [] for r in rows}
    if rows:
        for repayment in db.scalars(
            select(LoanRepayment)
            .where(LoanRepayment.loan_id.in_(list(paid)))
            .order_by(LoanRepayment.paid_on, LoanRepayment.recorded_at)
        ):
            paid[repayment.loan_id].append(repayment)
    result = []
    for row in rows:
        lender, owner = (
            names.get(row.shareholder_id, ("", None))
            if row.shareholder_id
            else (row.lender_name or "", None)
        )
        made = [policy.Repayment(r.kind, r.amount_xaf) for r in paid[row.id]]
        result.append(
            LoanOut(
                id=row.id,
                lender_kind=row.lender_kind,
                lender=lender,
                mine=owner == viewer,
                amount_xaf=row.amount_xaf,
                currency=row.currency,
                amount_original=row.amount_original,
                granted_on=row.granted_on,
                maturity_on=row.maturity_on,
                monthly_interest_rate=row.monthly_interest_rate,
                conditions=row.conditions,
                rationale=row.rationale,
                outstanding_xaf=policy.outstanding(row.amount_xaf, made),
                interest_paid_xaf=sum(
                    (r.amount_xaf for r in made if r.kind == "interest"), Decimal(0)
                ),
                repayments=[
                    RepaymentOut(kind=r.kind, amount_xaf=r.amount_xaf, paid_on=r.paid_on)
                    for r in paid[row.id]
                ],
            )
        )
    return result


def _permissions(db: Session, session: CurrentSession, at: datetime) -> frozenset[Permission]:
    return effective_permissions(
        roles_of(db, session.user_id, at), session.amr, session.passkey_count
    )


@router.get("/loans", response_model=LoanView)
def list_loans(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN)],
    db: DB,
) -> LoanView:
    instant = now(request)
    permissions = _permissions(db, session, instant)
    query = select(CompanyLoan).order_by(CompanyLoan.granted_on.desc(), CompanyLoan.id)
    if Permission.LOANS_READ not in permissions:
        # Un associé voit ses propres prêts seulement.
        query = query.join(Shareholder, Shareholder.id == CompanyLoan.shareholder_id).where(
            Shareholder.user_id == session.user_id
        )
    manage = Permission.LOANS_MANAGE in permissions
    names = _shareholder_names(db) if manage else {}
    return LoanView(
        loans=_out(db, list(db.scalars(query)), session.user_id),
        can_manage=manage,
        shareholders=sorted(
            (Lender(shareholder_id=sid, name=name) for sid, (name, _) in names.items()),
            key=lambda lender: lender.name,
        ),
    )


@router.post("/loans", response_model=LoanOut, status_code=201)
def record_loan(
    request: Request,
    body: LoanIn,
    session: Annotated[CurrentSession, requires(Permission.LOANS_MANAGE, csrf=True)],
    db: DB,
) -> LoanOut:
    instant = now(request)
    if body.shareholder_id is not None and db.get(Shareholder, body.shareholder_id) is None:
        raise _refused(422, "shareholder_not_found", "Associé introuvable.")
    if body.granted_on > instant.date():
        raise _refused(422, "loan_in_future", "Un prêt ne peut pas être daté du futur.")
    row = CompanyLoan(
        lender_kind=body.lender_kind,
        shareholder_id=body.shareholder_id,
        lender_name=body.lender_name,
        amount_original=body.amount,
        currency=body.currency,
        amount_xaf=to_xaf(body.amount, Currency(body.currency)),
        granted_on=body.granted_on,
        maturity_on=body.maturity_on,
        monthly_interest_rate=body.monthly_interest_rate,
        conditions=body.conditions,
        rationale=body.rationale,
        recorded_by=session.user_id,
        recorded_at=instant,
    )
    db.add(row)
    db.flush()
    # Journal : identifiants seulement (jamais le nom d'un tiers).
    record_event(
        db,
        category=Category.BUSINESS,
        action="loan.recorded",
        actor_id=session.user_id,
        resource_type="company_loan",
        resource_id=row.id,
        occurred_at=instant,
        after={"lender_kind": row.lender_kind, "shareholder_id": row.shareholder_id},
        rationale=body.rationale,
        chain=CHAIN,
    )
    db.commit()
    return _out(db, [row], session.user_id)[0]


@router.post("/loans/{loan_id}/repayments", response_model=LoanOut, status_code=201)
def record_repayment(
    request: Request,
    loan_id: uuid.UUID,
    body: RepaymentIn,
    session: Annotated[CurrentSession, requires(Permission.LOANS_MANAGE, csrf=True)],
    db: DB,
) -> LoanOut:
    instant = now(request)
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.loan.{loan_id}"},
    )
    loan = db.get(CompanyLoan, loan_id)
    if loan is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if body.paid_on > instant.date() or body.paid_on < loan.granted_on:
        raise _refused(422, "repayment_date_refused", "Date de remboursement impossible.")
    made = [
        policy.Repayment(r.kind, r.amount_xaf)
        for r in db.scalars(select(LoanRepayment).where(LoanRepayment.loan_id == loan_id))
    ]
    amount_xaf = to_xaf(body.amount, Currency(body.currency))
    decision = policy.may_repay(loan.amount_xaf, made, policy.Repayment(body.kind, amount_xaf))
    if not decision.allowed:
        raise _refused(409, "repayment_refused", decision.reason or "Refusé.")
    entry = LoanRepayment(
        loan_id=loan_id,
        kind=body.kind,
        amount_original=body.amount,
        currency=body.currency,
        amount_xaf=amount_xaf,
        paid_on=body.paid_on,
        rationale=body.rationale,
        recorded_by=session.user_id,
        recorded_at=instant,
    )
    db.add(entry)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="loan.repaid",
        actor_id=session.user_id,
        resource_type="company_loan",
        resource_id=loan_id,
        occurred_at=instant,
        after={"repayment_id": entry.id, "kind": body.kind},
        rationale=body.rationale,
        chain=CHAIN,
    )
    db.commit()
    return _out(db, [loan], session.user_id)[0]
