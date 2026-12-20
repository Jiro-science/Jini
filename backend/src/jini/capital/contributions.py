"""Transparence des apports (SPEC §6.B, pilier de Jini, ADR-0021) : qui a apporté quoi, phase par
phase, avec le justificatif de chaque versement.

Périmètre (SPEC §3.2, confirmé par le porteur le 20 décembre 2026) : fondateurs, Président et
finance voient les apports de chacun ; un associé extérieur voit les siens, sans le total de la
phase (il révélerait ceux des autres). Les justificatifs suivent la même règle que le registre,
revérifiée au téléchargement ; chaque lien sert une fois et chaque lecture est auditée.

- `GET  /api/capital/contributions` ;
- `GET  /api/capital/movements/{id}/files`, `POST …/files/{file_id}/link`,
  `GET /api/capital/movements/files/download/{token}`.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jini.capital.models import CapitalMovement, CapitalMovementFile, Shareholder
from jini.capital.program_models import FundingRound, InvestmentProgram, ProgramPhase
from jini.capital.service import current_status, events_of, objection_period, shareholder_ranks
from jini.db.session import db_session
from jini.files.models import StoredFile
from jini.files.routes import FileList, LinkOut, attached, issue_link, serve, take_link
from jini.http.file_response import VerifiedFileResponse
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.organisation.models import PersonProfile
from jini.policies.capital import MovementStatus
from jini.statutes.service import objection_days

router = APIRouter(tags=["capital"])
DB = Annotated[Session, Depends(db_session, scope="function")]
NOT_FOUND = {"code": "movement_not_found", "message": "Mouvement introuvable."}
# Ce qui fait entrer de la valeur dans la société. Une cession change de mains, sans apport.
PAID_IN = ("capital_payment", "cash_contribution", "in_kind_contribution")


class PaymentOut(BaseModel):
    id: uuid.UUID
    type: str
    occurred_on: date
    amount_xaf: Decimal
    rationale: str
    files: int


class ContributionOut(BaseModel):
    shareholder_id: uuid.UUID
    name: str
    # Rang d'enregistrement : la même personne garde la même couleur partout.
    rank: int
    shares: int
    promised_xaf: Decimal
    paid_xaf: Decimal
    remaining_xaf: Decimal
    # Part des apports de la phase, en pour cent ; None si on ne voit pas ceux des autres.
    percent: Decimal | None
    payments: list[PaymentOut]


class StageOut(BaseModel):
    """Une phase de financement, ou une levée sans phase, ou ce qui n'est rattaché à rien."""

    key: str
    title: str | None
    program: str | None
    why: str | None
    started_on: date
    paid_xaf: Decimal | None
    contributions: list[ContributionOut]


class ContributionsView(BaseModel):
    everyone: bool
    stages: list[StageOut]


@dataclass
class _Line:
    shares: int = 0
    promised: Decimal = Decimal(0)
    settled: Decimal = Decimal(0)
    paid: Decimal = Decimal(0)
    payments: list[CapitalMovement] = field(default_factory=list)


def _everyone(request: Request, db: Session, session: CurrentSession) -> bool:
    roles = roles_of(db, session.user_id, now(request))
    return Permission.CAPITAL_READ in effective_permissions(
        roles, session.amr, session.passkey_count
    )


def _own(db: Session, session: CurrentSession) -> uuid.UUID | None:
    return db.scalar(select(Shareholder.id).where(Shareholder.user_id == session.user_id))


@router.get("/capital/contributions", response_model=ContributionsView)
def contributions(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN)],
    db: DB,
) -> ContributionsView:
    instant = now(request)
    period = objection_period(objection_days(db, request.app.state.settings))
    everyone, mine = _everyone(request, db, session), _own(db, session)
    rows = list(db.scalars(select(CapitalMovement).order_by(CapitalMovement.occurred_on)))
    events = events_of(db, [r.id for r in rows])
    effective = {
        r.id: r
        for r in rows
        if current_status(r, events[r.id], instant, period) is MovementStatus.EFFECTIVE
    }
    rounds = {r.id: r for r in db.scalars(select(FundingRound))}
    phases = {p.id: p for p in db.scalars(select(ProgramPhase))}
    programs = {p.id: p for p in db.scalars(select(InvestmentProgram))}
    files: dict[uuid.UUID, int] = {
        movement: count
        for movement, count in db.execute(
            select(CapitalMovementFile.movement_id, func.count()).group_by(
                CapitalMovementFile.movement_id
            )
        )
    }

    def stage_of(row: CapitalMovement) -> str:
        # Un versement suit la phase de sa souscription, une correction celle de sa cible.
        linked = row.subscription_id or row.corrects_id
        source = effective.get(linked) if linked else row
        round_id = source.funding_round_id if source else None
        if round_id is None:
            return "none"
        return str(rounds[round_id].phase_id or round_id)

    stages: dict[str, dict[uuid.UUID, _Line]] = {}
    started: dict[str, date] = {}
    for row in effective.values():
        if row.type not in ("subscription", "correction", *PAID_IN):
            continue
        if not everyone and row.shareholder_id != mine:
            continue
        key = stage_of(row)
        started[key] = min(started.get(key, row.occurred_on), row.occurred_on)
        line = stages.setdefault(key, {}).setdefault(row.shareholder_id, _Line())
        line.shares += row.shares
        if row.type == "subscription":
            line.promised += row.amount_xaf
            continue
        if row.type == "correction":  # comme dans la répartition : elle porte sur les actions
            continue
        line.paid += row.amount_xaf
        line.payments.append(row)
        if row.type == "capital_payment":
            line.settled += row.amount_xaf

    ranks = shareholder_ranks(db)
    names = {
        sid: f"{given} {family}"
        for sid, given, family in db.execute(
            select(Shareholder.id, PersonProfile.given_name, PersonProfile.family_name).join(
                PersonProfile, PersonProfile.user_id == Shareholder.user_id
            )
        )
    }
    named: dict[str, tuple[str, uuid.UUID | None, str]] = {}
    for funding in rounds.values():
        phase = phases.get(funding.phase_id) if funding.phase_id else None
        title, why = (phase.name, phase.rationale) if phase else (funding.name, funding.rationale)
        named[str(funding.phase_id or funding.id)] = (title, funding.program_id, why)

    out = []
    for key in sorted(stages, key=lambda k: (started[k], k)):
        lines = stages[key]
        total = sum((line.paid for line in lines.values()), Decimal(0))
        about = named.get(key)
        program_id = about[1] if about else None
        out.append(
            StageOut(
                key=key,
                title=about[0] if about else None,
                program=programs[program_id].name if program_id else None,
                why=about[2] if about else None,
                started_on=started[key],
                paid_xaf=total if everyone else None,
                contributions=[
                    ContributionOut(
                        shareholder_id=sid,
                        name=names.get(sid, ""),
                        rank=ranks[sid],
                        shares=line.shares,
                        promised_xaf=line.promised,
                        paid_xaf=line.paid,
                        remaining_xaf=max(line.promised - line.settled, Decimal(0)),
                        percent=(line.paid * 100 / total).quantize(Decimal("0.1"))
                        if everyone and total
                        else None,
                        payments=[
                            PaymentOut(
                                id=p.id,
                                type=p.type,
                                occurred_on=p.occurred_on,
                                amount_xaf=p.amount_xaf,
                                rationale=p.rationale,
                                files=files.get(p.id, 0),
                            )
                            for p in line.payments
                        ],
                    )
                    for sid, line in sorted(
                        lines.items(), key=lambda item: (-item[1].paid, ranks[item[0]])
                    )
                ],
            )
        )
    return ContributionsView(everyone=everyone, stages=out)


# --- Justificatifs d'un mouvement ---


def _sees(request: Request, db: Session, session: CurrentSession, movement_id: uuid.UUID) -> bool:
    row = db.get(CapitalMovement, movement_id)
    if row is None:
        return False
    return _everyone(request, db, session) or row.shareholder_id == _own(db, session)


@router.get("/capital/movements/{movement_id}/files", response_model=FileList)
def movement_files(
    request: Request,
    movement_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN)],
    db: DB,
) -> FileList:
    if not _sees(request, db, session, movement_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return attached(
        db,
        select(CapitalMovementFile.file_id).where(CapitalMovementFile.movement_id == movement_id),
    )


@router.post("/capital/movements/{movement_id}/files/{file_id}/link", response_model=LinkOut)
def movement_file_link(
    request: Request,
    movement_id: uuid.UUID,
    file_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN, csrf=True)],
    db: DB,
) -> LinkOut:
    joined = db.scalar(
        select(CapitalMovementFile.id).where(
            CapitalMovementFile.movement_id == movement_id, CapitalMovementFile.file_id == file_id
        )
    )
    if joined is None or not _sees(request, db, session, movement_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return issue_link(
        request, db, session.user_id, file_id, "/api/capital/movements/files/download"
    )


@router.get("/capital/movements/files/download/{token}", response_class=VerifiedFileResponse)
def movement_file_download(
    request: Request,
    token: str,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN)],
    db: DB,
) -> VerifiedFileResponse:
    """Périmètre revérifié ici : un droit retiré depuis la création du lien ferme l'accès."""
    link = take_link(request, db, session.user_id, token)
    owners = db.scalars(
        select(CapitalMovementFile.movement_id).where(CapitalMovementFile.file_id == link.file_id)
    )
    row = db.get(StoredFile, link.file_id)
    if row is None or not any(_sees(request, db, session, owner) for owner in owners):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return serve(request, db, session.user_id, link, row)
