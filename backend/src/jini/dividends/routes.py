"""Dividendes : routes (SPEC §6.B, RG-09, circuit 5.2).

- `GET /api/dividends` : qui voit tout le capital voit chaque distribution et chaque part ; un
  associé ne voit que les distributions effectives et sa propre part (§3.2, réponse filtrée).
- `POST /api/dividends/preview` : calcul sans enregistrement (réserve minimale, distribuable,
  parts) ; bloqué tant que la réserve légale et la règle de répartition ne sont pas saisies.
- `POST /api/dividends` : proposer la distribution votée, liée à la décision d'assemblée
  (finance ; recours : Président). Les parts sont figées à la proposition. Une seule par décision
  et par exercice ; une erreur se corrige par une distribution liée, avec un pourquoi, qui suit le
  même circuit et remplace l'autre une fois effective (RG-51).
- `POST /api/dividends/{id}/validate|reject|oppose` : circuit 5.2, authentification récente.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Self

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Context
from jini.capital.circuit import act, as_policy, events_of, record
from jini.capital.models import Shareholder
from jini.capital.program_routes import decision_effective
from jini.capital.service import holders
from jini.db.locks import one_at_a_time
from jini.db.session import db_session
from jini.decisions.models import Decision
from jini.dividends.models import DividendDistribution, DividendLine
from jini.dividends.service import (
    CIRCUIT,
    holdings_at,
    recorded,
    reserve_so_far,
    shareholder_names,
    subscribed_capital,
)
from jini.entries import EntryModel
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.policies import dividends as policy
from jini.policies.capital import (
    EventKind,
    MovementStatus,
    ObjectionPeriod,
    may_oppose,
    may_propose,
    may_validate,
)
from jini.statutes.routes import DecisionRef, effective_decisions
from jini.statutes.service import dividend_statutes, objection_terms

router = APIRouter(tags=["dividends"])
DB = Annotated[Session, Depends(db_session, scope="function")]
Xaf = Annotated[Decimal, Field(ge=0, max_digits=20, decimal_places=0)]


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _period(request: Request, db: Session) -> ObjectionPeriod:
    return objection_terms(db, request.app.state.settings)


class LineOut(BaseModel):
    shareholder_id: uuid.UUID
    name: str
    weight: int
    amount_xaf: Decimal


class DistributionOut(BaseModel):
    id: uuid.UUID
    decision_title: str
    decided_on: date | None
    fiscal_year: int
    profit_xaf: Decimal
    reserve_allocation_xaf: Decimal
    amount_xaf: Decimal
    rule: str
    status: str
    lines: list[LineOut]
    can_validate: bool
    can_oppose: bool
    correction_reason: str | None
    can_correct: bool
    # Pour préparer une correction, à qui peut la proposer.
    proposal: "SavedProposal | None"


class SavedProposal(BaseModel):
    decision_id: uuid.UUID
    retained_xaf: Decimal
    share_capital_xaf: Decimal
    reserve_before_xaf: Decimal


class StatutesOut(BaseModel):
    reserve_rate: Decimal | None
    reserve_cap: Decimal | None
    rule: str | None
    missing: list[str]


class DividendView(BaseModel):
    distributions: list[DistributionOut]
    detail: bool
    can_propose: bool
    statutes: StatutesOut | None
    decisions: list[DecisionRef]
    reserve_before_xaf: Decimal | None


@router.get("/dividends", response_model=DividendView)
def dividends(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN)],
    db: DB,
) -> DividendView:
    instant, period = now(request), _period(request, db)
    detail = Permission.CAPITAL_READ in effective_permissions(
        roles_of(db, session.user_id, instant), session.amr, session.passkey_count
    )
    mine = db.scalar(select(Shareholder.id).where(Shareholder.user_id == session.user_id))
    found = recorded(db, instant, period)
    rows, known = [row for row, _ in found], [item for _, item in found]
    events = events_of(db, CIRCUIT, [r.id for r in rows])
    lines: dict[uuid.UUID, list[DividendLine]] = {}
    for line in db.scalars(select(DividendLine)):
        lines.setdefault(line.distribution_id, []).append(line)
    names = shareholder_names(
        db, {line.shareholder_id for group in lines.values() for line in group}
    )
    decisions = {d.id: d for d in db.scalars(select(Decision))}
    role_holders = holders(db, instant)
    can_propose = may_propose(session.user_id, frozenset(), role_holders).allowed
    out = []
    for row, item in found:
        status = item.status
        visible = lines.get(row.id, [])
        can_correct = detail and can_propose and policy.may_correct(row.id, known).allowed
        if not detail:
            if status not in (MovementStatus.EFFECTIVE.value, "corrected"):
                continue
            visible = [line for line in visible if line.shareholder_id == mine]
            if not visible:
                continue
        policy_row = as_policy(row, events[row.id])
        decision = decisions.get(row.decision_id)
        out.append(
            DistributionOut(
                id=row.id,
                decision_title=decision.title if decision else "",
                decided_on=decision.decided_on if decision else None,
                fiscal_year=row.fiscal_year,
                profit_xaf=row.profit_xaf,
                reserve_allocation_xaf=row.reserve_allocation_xaf,
                amount_xaf=row.amount_xaf,
                rule=row.rule,
                status=status,
                lines=[
                    LineOut(
                        shareholder_id=line.shareholder_id,
                        name=names.get(line.shareholder_id, ""),
                        weight=line.weight,
                        amount_xaf=line.amount_xaf,
                    )
                    for line in sorted(visible, key=lambda item: -item.amount_xaf)
                ],
                can_validate=detail
                and may_validate(
                    session.user_id, policy_row, role_holders, instant, period
                ).allowed,
                can_oppose=detail
                and may_oppose(session.user_id, policy_row, role_holders, instant, period).allowed,
                correction_reason=row.correction_reason if detail else None,
                can_correct=can_correct,
                proposal=SavedProposal(
                    decision_id=row.decision_id,
                    retained_xaf=row.retained_xaf,
                    share_capital_xaf=row.share_capital_xaf,
                    reserve_before_xaf=row.reserve_before_xaf,
                )
                if can_correct
                else None,
            )
        )
    statutes = dividend_statutes(db, instant, period) if detail else None
    return DividendView(
        distributions=out,
        detail=detail,
        can_propose=can_propose,
        statutes=StatutesOut(
            reserve_rate=statutes.reserve_rate,
            reserve_cap=statutes.reserve_cap,
            rule=statutes.rule,
            missing=policy.missing(statutes),
        )
        if statutes
        else None,
        decisions=effective_decisions(db, instant) if can_propose else [],
        reserve_before_xaf=reserve_so_far(db, instant, period) if can_propose else None,
    )


class ProposalIn(EntryModel):
    decision_id: uuid.UUID
    fiscal_year: int = Field(ge=2000, le=2200)
    profit_xaf: Annotated[Decimal, Field(max_digits=20, decimal_places=0)]
    retained_xaf: Xaf = Decimal(0)
    share_capital_xaf: Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=0)] | None = (
        None
    )
    reserve_before_xaf: Xaf | None = None
    reserve_allocation_xaf: Xaf
    amount_xaf: Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=0)]
    # Distribution effective que celle-ci corrige, et pourquoi (RG-51).
    corrects_id: uuid.UUID | None = None
    correction_reason: Annotated[str, Field(min_length=3, max_length=500)] | None = None

    @model_validator(mode="after")
    def _why(self) -> Self:
        if (self.corrects_id is None) != (self.correction_reason is None):
            raise ValueError("une correction porte son pourquoi")
        return self

    @field_validator("profit_xaf")
    @classmethod
    def _profit(cls, value: Decimal) -> Decimal:
        if abs(value) >= Decimal(10) ** 19:
            raise ValueError("montant trop grand")
        return value


class PreviewOut(BaseModel):
    allowed: bool
    reason: str | None
    missing: list[str]
    share_capital_xaf: Decimal
    reserve_before_xaf: Decimal
    minimum_reserve_xaf: Decimal | None
    distributable_xaf: Decimal
    nearest_exact_xaf: Decimal | None
    lines: list[LineOut]


def _compute(
    db: Session, body: ProposalIn, at: datetime, period: ObjectionPeriod
) -> tuple[PreviewOut, Decision, policy.Statutes, dict[uuid.UUID, int]]:
    decision = db.get(Decision, body.decision_id)
    if decision is None or not decision_effective(db, decision, at):
        raise _refused(422, "decision_not_effective", "Choisir une décision effective.")
    statutes = dividend_statutes(db, at, period)
    holdings = holdings_at(db, decision.decided_on, at, period)
    share_capital = body.share_capital_xaf or subscribed_capital(
        db, decision.decided_on, at, period
    )
    reserve_before = (
        body.reserve_before_xaf
        if body.reserve_before_xaf is not None
        else reserve_so_far(db, at, period)
    )
    proposal = policy.Proposal(
        profit_xaf=body.profit_xaf,
        retained_xaf=body.retained_xaf,
        share_capital_xaf=share_capital if share_capital > 0 else Decimal(1),
        reserve_before_xaf=reserve_before,
        reserve_allocation_xaf=body.reserve_allocation_xaf,
        amount_xaf=body.amount_xaf,
    )
    decision_check = policy.check(proposal, statutes, holdings)
    weights = policy.weights(statutes.rule, holdings) if statutes.rule else {}
    parts = policy.split(body.amount_xaf, weights) if weights else None
    names = shareholder_names(db, set(weights))
    minimum = (
        policy.minimum_reserve(proposal, statutes.reserve_rate, statutes.reserve_cap)
        if statutes.reserve_rate is not None and statutes.reserve_cap is not None
        else None
    )
    preview = PreviewOut(
        allowed=decision_check.allowed and share_capital > 0,
        reason=decision_check.reason
        if not decision_check.allowed
        else (None if share_capital > 0 else "Saisir le capital social"),
        missing=policy.missing(statutes),
        share_capital_xaf=share_capital,
        reserve_before_xaf=reserve_before,
        minimum_reserve_xaf=minimum,
        distributable_xaf=policy.distributable(proposal),
        nearest_exact_xaf=policy.nearest_exact(body.amount_xaf, weights)
        if weights and parts is None
        else None,
        lines=[
            LineOut(
                shareholder_id=shareholder,
                name=names.get(shareholder, ""),
                weight=weights[shareholder],
                amount_xaf=amount,
            )
            for shareholder, amount in sorted((parts or {}).items(), key=lambda item: -item[1])
        ],
    )
    return preview, decision, statutes, weights


def _may_propose(db: Session, session: CurrentSession, at: datetime) -> None:
    allowed = may_propose(session.user_id, frozenset(), holders(db, at))
    if not allowed.allowed:
        raise _refused(403, "dividend_propose_refused", allowed.reason or "Refusé.")


def _may_record(db: Session, body: ProposalIn, at: datetime, period: ObjectionPeriod) -> None:
    known = [item for _, item in recorded(db, at, period)]
    allowed = policy.may_record(body.decision_id, body.fiscal_year, known, body.corrects_id)
    if not allowed.allowed:
        raise _refused(409, "dividend_already_recorded", allowed.reason or "Refusé.")


@router.post("/dividends/preview", response_model=PreviewOut)
def preview(
    request: Request,
    body: ProposalIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_PROPOSE, csrf=True)],
    db: DB,
) -> PreviewOut:
    instant = now(request)
    _may_propose(db, session, instant)
    _may_record(db, body, instant, _period(request, db))
    return _compute(db, body, instant, _period(request, db))[0]


class ActionOut(BaseModel):
    id: uuid.UUID
    status: str


@router.post("/dividends", response_model=ActionOut, status_code=201)
def propose(
    request: Request,
    body: ProposalIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_PROPOSE, csrf=True)],
    db: DB,
) -> ActionOut:
    instant = now(request)
    _may_propose(db, session, instant)
    # Une proposition à la fois, avant de lire celles qui existent.
    if body.corrects_id is not None:
        one_at_a_time(db, "dividend_correction", body.corrects_id)
    one_at_a_time(db, "dividend_decision", body.decision_id)
    _may_record(db, body, instant, _period(request, db))
    result, decision, statutes, weights = _compute(db, body, instant, _period(request, db))
    if not result.allowed or statutes.reserve_rate is None or statutes.reserve_cap is None:
        raise _refused(422, "dividend_blocked", result.reason or "Distribution impossible.")
    row = DividendDistribution(
        decision_id=decision.id,
        fiscal_year=body.fiscal_year,
        profit_xaf=body.profit_xaf,
        retained_xaf=body.retained_xaf,
        share_capital_xaf=result.share_capital_xaf,
        reserve_before_xaf=result.reserve_before_xaf,
        reserve_allocation_xaf=body.reserve_allocation_xaf,
        amount_xaf=body.amount_xaf,
        reserve_rate=statutes.reserve_rate,
        reserve_cap=statutes.reserve_cap,
        rule=statutes.rule or "",
        proposed_by=session.user_id,
        proposed_at=instant,
        corrects_id=body.corrects_id,
        correction_reason=body.correction_reason,
    )
    db.add(row)
    db.flush()
    for line in result.lines:
        db.add(
            DividendLine(
                distribution_id=row.id,
                shareholder_id=line.shareholder_id,
                weight=weights[line.shareholder_id],
                amount_xaf=line.amount_xaf,
            )
        )
    record(
        db,
        CIRCUIT,
        row.id,
        "proposed",
        actor=session.user_id,
        at=instant,
        context=_context(request),
        reason=body.correction_reason,
        after={
            "decision_id": str(decision.id),
            "amount_xaf": str(row.amount_xaf),
            **({"corrects_id": str(row.corrects_id)} if row.corrects_id else {}),
        },
    )
    return ActionOut(id=row.id, status=MovementStatus.PROPOSED.value)


class ReasonIn(BaseModel):
    reason: str = Field(max_length=500)

    @field_validator("reason")
    @classmethod
    def _check(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("motif trop court")
        return value


def _act(
    request: Request,
    db: Session,
    session: CurrentSession,
    distribution_id: uuid.UUID,
    kind: EventKind,
    reason: str | None,
) -> ActionOut:
    status = act(
        request,
        db,
        session,
        CIRCUIT,
        distribution_id,
        kind,
        reason,
        _period(request, db),
        _context(request),
    )
    return ActionOut(id=distribution_id, status=status)


@router.post("/dividends/{distribution_id}/validate", response_model=ActionOut)
def validate(
    request: Request,
    distribution_id: uuid.UUID,
    session: Annotated[
        CurrentSession, requires(Permission.CAPITAL_VALIDATE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ActionOut:
    return _act(request, db, session, distribution_id, EventKind.VALIDATED, None)


@router.post("/dividends/{distribution_id}/reject", response_model=ActionOut)
def reject(
    request: Request,
    distribution_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[
        CurrentSession, requires(Permission.CAPITAL_VALIDATE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ActionOut:
    return _act(request, db, session, distribution_id, EventKind.REJECTED, body.reason)


@router.post("/dividends/{distribution_id}/oppose", response_model=ActionOut)
def oppose(
    request: Request,
    distribution_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[
        CurrentSession, requires(Permission.CAPITAL_OPPOSE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ActionOut:
    return _act(request, db, session, distribution_id, EventKind.OPPOSED, body.reason)
