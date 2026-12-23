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
from jini.capital.service import CHAIN, holders
from jini.company_settings.service import current
from jini.dates import EntryDate, local_day
from jini.db.session import db_session
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.loans.models import (
    CompanyLoan,
    LoanInterestReview,
    LoanInterestTerms,
    LoanRepayment,
)
from jini.organisation.models import PersonProfile
from jini.policies import interest as interest_policy
from jini.policies import loans as policy

router = APIRouter(tags=["loans"])
DB = Annotated[Session, Depends(db_session, scope="function")]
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
    granted_on: EntryDate
    maturity_on: EntryDate | None = None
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
    paid_on: EntryDate
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _why(value)


class RepaymentOut(BaseModel):
    kind: str
    amount_xaf: Decimal
    paid_on: date


class TermsOut(BaseModel):
    id: uuid.UUID
    method: str
    day_count: str
    rationale: str
    proposed_at: datetime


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
    # Méthode d'intérêts appliquée (« none » par défaut) et intérêts courus non versés, indicatifs.
    interest_method: str
    day_count: str | None
    interest_due_xaf: Decimal | None
    # Méthode proposée qui attend le Président, s'il y en a une.
    pending_terms: TermsOut | None
    can_review: bool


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


def _terms(
    db: Session, loan_ids: list[uuid.UUID]
) -> dict[uuid.UUID, tuple[LoanInterestTerms | None, LoanInterestTerms | None]]:
    """Pour chaque prêt : la méthode appliquée et celle qui attend le Président."""
    found: dict[uuid.UUID, tuple[LoanInterestTerms | None, LoanInterestTerms | None]] = {
        i: (None, None) for i in loan_ids
    }
    if not loan_ids:
        return found
    reviews = {
        r.terms_id: r.outcome
        for r in db.scalars(
            select(LoanInterestReview)
            .join(LoanInterestTerms, LoanInterestTerms.id == LoanInterestReview.terms_id)
            .where(LoanInterestTerms.loan_id.in_(loan_ids))
        )
    }
    for terms in db.scalars(
        select(LoanInterestTerms)
        .where(LoanInterestTerms.loan_id.in_(loan_ids))
        .order_by(LoanInterestTerms.proposed_at)
    ):
        applied, _pending = found[terms.loan_id]
        outcome = reviews.get(terms.id)
        if not terms.needs_approval or outcome == "approved":
            found[terms.loan_id] = (terms, None)
        elif outcome is None:
            found[terms.loan_id] = (applied, terms)
    return found


def _out(
    db: Session,
    rows: list[CompanyLoan],
    viewer: uuid.UUID,
    today: date,
    can_review: bool = False,
) -> list[LoanOut]:
    names = _shareholder_names(db)
    terms = _terms(db, [r.id for r in rows])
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
        applied, pending = terms[row.id]
        method = applied.method if applied else "none"
        due = (
            interest_policy.interest_due(
                row.amount_xaf,
                row.monthly_interest_rate,
                applied.method,
                applied.day_count,
                row.granted_on,
                [interest_policy.Payment(r.paid_on, r.kind, r.amount_xaf) for r in paid[row.id]],
                today,
            )
            if applied is not None and applied.method != "none"
            else None
        )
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
                interest_method=method,
                day_count=applied.day_count if applied else None,
                interest_due_xaf=due,
                pending_terms=TermsOut(
                    id=pending.id,
                    method=pending.method,
                    day_count=pending.day_count,
                    rationale=pending.rationale,
                    proposed_at=pending.proposed_at,
                )
                if pending
                else None,
                can_review=can_review and pending is not None and pending.proposed_by != viewer,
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
    presidents = holders(db, instant).presidents
    return LoanView(
        loans=_out(
            db,
            list(db.scalars(query)),
            session.user_id,
            local_day(instant),
            can_review=session.user_id in presidents,
        ),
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
    if body.granted_on > local_day(instant):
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
    return _out(db, [row], session.user_id, local_day(instant))[0]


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
    if body.paid_on > local_day(instant) or body.paid_on < loan.granted_on:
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
    return _out(db, [loan], session.user_id, local_day(instant))[0]


class TermsIn(BaseModel):
    method: Literal["none", "simple", "compound"]
    day_count: Literal["30_360", "actual_365"] = "30_360"
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _why(value)


class TermsSaved(BaseModel):
    id: uuid.UUID
    status: str  # « applied », « pending » ou « rejected »


def _lock(db: Session, loan_id: uuid.UUID) -> CompanyLoan:
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.loan.{loan_id}"},
    )
    loan = db.get(CompanyLoan, loan_id)
    if loan is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return loan


@router.post("/loans/{loan_id}/interest", response_model=TermsSaved, status_code=201)
def propose_interest(
    request: Request,
    loan_id: uuid.UUID,
    body: TermsIn,
    session: Annotated[CurrentSession, requires(Permission.LOANS_MANAGE, csrf=True)],
    db: DB,
) -> TermsSaved:
    """La finance choisit la méthode ; validée par le Président si le réglage l'exige."""
    instant = now(request)
    loan = _lock(db, loan_id)
    needs = bool(current(request, db).loan_interest_needs_president)
    terms = LoanInterestTerms(
        loan_id=loan.id,
        method=body.method,
        day_count=body.day_count,
        rationale=body.rationale,
        needs_approval=needs,
        proposed_by=session.user_id,
        proposed_at=instant,
    )
    db.add(terms)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="loan_interest.proposed",
        actor_id=session.user_id,
        resource_type="loan_interest_terms",
        resource_id=terms.id,
        occurred_at=instant,
        after={"loan_id": str(loan.id), "method": terms.method, "day_count": terms.day_count},
        rationale=body.rationale,
        chain=CHAIN,
    )
    return TermsSaved(id=terms.id, status="pending" if needs else "applied")


class ReviewIn(BaseModel):
    outcome: Literal["approved", "rejected"]
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _motivated(self) -> "ReviewIn":
        if self.outcome == "rejected":
            self.reason = _why(self.reason or "")
        return self


@router.post("/loans/interest/{terms_id}/review", response_model=TermsSaved)
def review_interest(
    request: Request,
    terms_id: uuid.UUID,
    body: ReviewIn,
    session: Annotated[
        CurrentSession, requires(Permission.LOANS_INTEREST_REVIEW, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> TermsSaved:
    instant = now(request)
    terms = db.get(LoanInterestTerms, terms_id)
    if terms is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    _lock(db, terms.loan_id)
    reviewed = (
        db.scalar(select(LoanInterestReview.id).where(LoanInterestReview.terms_id == terms.id))
        is not None
    )
    decision = policy.may_review_interest(
        session.user_id,
        terms.proposed_by,
        frozenset(holders(db, instant).presidents),
        reviewed or not terms.needs_approval,
    )
    if not decision.allowed:
        raise _refused(403, "interest_review_refused", decision.reason or "Refusé.")
    db.add(
        LoanInterestReview(
            terms_id=terms.id,
            outcome=body.outcome,
            reason=body.reason,
            reviewed_by=session.user_id,
            reviewed_at=instant,
        )
    )
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action=f"loan_interest.{body.outcome}",
        actor_id=session.user_id,
        resource_type="loan_interest_terms",
        resource_id=terms.id,
        occurred_at=instant,
        rationale=body.reason,
        chain=CHAIN,
    )
    return TermsSaved(id=terms.id, status="applied" if body.outcome == "approved" else "rejected")
