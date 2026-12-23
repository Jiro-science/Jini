"""Programmes d'investissement et levées (SPEC §6.B).

- Lecture : toute personne qui voit le capital (associés compris) ; les montants affichés
  sont des totaux par programme, jamais la part d'une personne (fiche associé).
- Création : la finance et le Président (choix prudent, journal #83) ; une levée exige une
  décision **effective** du registre des décisions, qui fixe son prix (§6.B).
- Ajout seul : un programme, une phase ou une levée ne se modifient pas.
- L'argent levé par programme se calcule à partir des libérations effectives des souscriptions
  rattachées à ses levées (§6.B).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from jini.audit.journal import Category, record_event
from jini.capital.models import CapitalMovement, CapitalMovementEvent
from jini.capital.program_models import FundingRound, InvestmentProgram, ProgramPhase
from jini.capital.service import CHAIN, holders
from jini.dates import EntryDate
from jini.db.session import db_session
from jini.decisions.models import Decision, DecisionConfirmation
from jini.entries import EntryModel
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now

router = APIRouter(tags=["capital"])
DB = Annotated[Session, Depends(db_session, scope="function")]
Amount = Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=2)]


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _why(value: str) -> str:
    value = " ".join(value.split())
    if len(value) < 3:
        raise ValueError("pourquoi trop court")
    return value


def decision_effective(db: Session, decision: Decision, at: datetime) -> bool:
    """Inscrite par le Président, ou confirmée par lui (ADR-0017)."""
    if decision.recorded_by in holders(db, at).presidents:
        return True
    return (
        db.scalar(
            select(DecisionConfirmation.id).where(DecisionConfirmation.decision_id == decision.id)
        )
        is not None
    )


class PhaseIn(EntryModel):
    name: str = Field(min_length=2, max_length=120)
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _why(value)


class ProgramIn(EntryModel):
    name: str = Field(min_length=3, max_length=120)
    rationale: str = Field(max_length=500)
    phases: list[PhaseIn] = Field(default_factory=list, max_length=50)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _why(value)


class RoundIn(EntryModel):
    name: str = Field(min_length=3, max_length=120)
    decision_id: uuid.UUID
    program_id: uuid.UUID | None = None
    phase_id: uuid.UUID | None = None
    reference_price: Amount
    founder_price: Amount | None = None
    valuation_xaf: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=0)
    opened_on: EntryDate
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _why(value)

    @model_validator(mode="after")
    def _phase(self) -> "RoundIn":
        if self.phase_id is not None and self.program_id is None:
            raise ValueError("une phase appartient à un programme")
        return self


class PhaseOut(BaseModel):
    id: uuid.UUID
    position: int
    name: str
    rationale: str


class RoundOut(BaseModel):
    id: uuid.UUID
    name: str
    decision_title: str
    program_id: uuid.UUID | None
    phase_id: uuid.UUID | None
    reference_price: Decimal
    founder_price: Decimal | None
    valuation_xaf: Decimal | None
    opened_on: date
    rationale: str


class ProgramOut(BaseModel):
    id: uuid.UUID
    name: str
    rationale: str
    phases: list[PhaseOut]
    # Libérations effectives des souscriptions rattachées aux levées du programme.
    raised_xaf: Decimal


class ProgramView(BaseModel):
    programs: list[ProgramOut]
    rounds: list[RoundOut]
    can_manage: bool


def raised_by_program(db: Session) -> dict[uuid.UUID, Decimal]:
    """Libérations effectives rattachées (par leur souscription) aux levées de chaque programme."""
    subscription = aliased(CapitalMovement)
    totals: dict[uuid.UUID, Decimal] = {}
    for program_id, amount in db.execute(
        select(FundingRound.program_id, CapitalMovement.amount_xaf)
        .join(subscription, subscription.id == CapitalMovement.subscription_id)
        .join(FundingRound, FundingRound.id == subscription.funding_round_id)
        .where(
            CapitalMovement.type == "capital_payment",
            CapitalMovement.id.in_(
                select(CapitalMovementEvent.movement_id).where(
                    CapitalMovementEvent.kind == "effective"
                )
            ),
            FundingRound.program_id.is_not(None),
        )
    ):
        if program_id is not None:
            totals[program_id] = totals.get(program_id, Decimal(0)) + amount
    return totals


def _view(db: Session, can_manage: bool) -> ProgramView:
    phases: dict[uuid.UUID, list[ProgramPhase]] = {}
    for phase in db.scalars(select(ProgramPhase).order_by(ProgramPhase.position)):
        phases.setdefault(phase.program_id, []).append(phase)
    raised = raised_by_program(db)
    titles = {did: title for did, title in db.execute(select(Decision.id, Decision.title))}
    return ProgramView(
        programs=[
            ProgramOut(
                id=p.id,
                name=p.name,
                rationale=p.rationale,
                phases=[
                    PhaseOut(id=f.id, position=f.position, name=f.name, rationale=f.rationale)
                    for f in phases.get(p.id, [])
                ],
                raised_xaf=raised.get(p.id, Decimal(0)),
            )
            for p in db.scalars(select(InvestmentProgram).order_by(InvestmentProgram.created_at))
        ],
        rounds=[
            RoundOut(
                id=r.id,
                name=r.name,
                decision_title=titles.get(r.decision_id, ""),
                program_id=r.program_id,
                phase_id=r.phase_id,
                reference_price=r.reference_price,
                founder_price=r.founder_price,
                valuation_xaf=r.valuation_xaf,
                opened_on=r.opened_on,
                rationale=r.rationale,
            )
            for r in db.scalars(select(FundingRound).order_by(FundingRound.opened_on))
        ],
        can_manage=can_manage,
    )


def _can_manage(db: Session, session: CurrentSession, at: datetime) -> bool:
    permissions = effective_permissions(
        roles_of(db, session.user_id, at), session.amr, session.passkey_count
    )
    return Permission.CAPITAL_PROGRAMS_MANAGE in permissions


@router.get("/capital/programs", response_model=ProgramView)
def list_programs(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN)],
    db: DB,
) -> ProgramView:
    return _view(db, _can_manage(db, session, now(request)))


@router.post("/capital/programs", response_model=ProgramView, status_code=201)
def create_program(
    request: Request,
    body: ProgramIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_PROGRAMS_MANAGE, csrf=True)],
    db: DB,
) -> ProgramView:
    instant = now(request)
    program = InvestmentProgram(
        name=" ".join(body.name.split()),
        rationale=body.rationale,
        created_by=session.user_id,
        created_at=instant,
    )
    db.add(program)
    db.flush()
    for position, phase in enumerate(body.phases, start=1):
        db.add(
            ProgramPhase(
                program_id=program.id,
                position=position,
                name=" ".join(phase.name.split()),
                rationale=phase.rationale,
            )
        )
    record_event(
        db,
        category=Category.BUSINESS,
        action="investment_program.created",
        actor_id=session.user_id,
        resource_type="investment_program",
        resource_id=program.id,
        occurred_at=instant,
        after={"phases": len(body.phases)},
        rationale=body.rationale,
        chain=CHAIN,
    )
    db.commit()
    return _view(db, True)


@router.post("/capital/rounds", response_model=ProgramView, status_code=201)
def create_round(
    request: Request,
    body: RoundIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_PROGRAMS_MANAGE, csrf=True)],
    db: DB,
) -> ProgramView:
    instant = now(request)
    decision = db.get(Decision, body.decision_id)
    if decision is None:
        raise _refused(422, "decision_not_found", "Décision introuvable.")
    if not decision_effective(db, decision, instant):
        raise _refused(
            422, "decision_not_effective", "La décision doit être effective (confirmée)."
        )
    if body.program_id is not None and db.get(InvestmentProgram, body.program_id) is None:
        raise _refused(422, "program_not_found", "Programme introuvable.")
    if body.phase_id is not None:
        phase = db.get(ProgramPhase, body.phase_id)
        if phase is None or phase.program_id != body.program_id:
            raise _refused(422, "phase_not_found", "Phase introuvable dans ce programme.")
    funding = FundingRound(
        name=" ".join(body.name.split()),
        decision_id=body.decision_id,
        program_id=body.program_id,
        phase_id=body.phase_id,
        reference_price=body.reference_price,
        founder_price=body.founder_price,
        valuation_xaf=body.valuation_xaf,
        opened_on=body.opened_on,
        rationale=body.rationale,
        created_by=session.user_id,
        created_at=instant,
    )
    db.add(funding)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="funding_round.created",
        actor_id=session.user_id,
        resource_type="funding_round",
        resource_id=funding.id,
        occurred_at=instant,
        after={"decision_id": body.decision_id, "program_id": body.program_id},
        rationale=body.rationale,
        chain=CHAIN,
    )
    db.commit()
    return _view(db, True)
