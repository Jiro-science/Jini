"""Confirmation et contestation de l'initialisation (ticket #16, 2e partie, ADR-0022).

Le Président et les fondateurs listés dans le fichier voient ce que l'initialisation a créé,
puis confirment que c'est bien ce qu'ils ont relu, ou contestent avec un motif.

- **Périmètre** : seules ces personnes voient le contenu ; pour toute autre, la page n'existe
  pas (404), sans révéler qu'une initialisation est en cours.
- **Action sensible** (RG-22) : connexion par passkey et authentification récente avec second
  facteur, même si les droits de la personne sont encore en attente.
- La règle (qui peut répondre, statut) est celle de `jini.policies.bootstrap` ; chaque réponse
  est en ajout seul et chaînée dans l'audit (UUID et codes ; le motif d'une contestation est
  le « pourquoi » de l'entrée).
- Une contestation alerte par mail tous les comptes du fichier, sans aucune donnée dans le mail.
"""

import logging
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.bootstrap.execute import LIBREVILLE
from jini.bootstrap.models import MAX_REASON, BootstrapReview, BootstrapRun
from jini.bootstrap.status import blocking_run, run_members, run_reviews
from jini.db.session import db_session
from jini.identity.models import CapacityAssignment, FunctionAssignment
from jini.identity.permissions import PASSKEY_AMR, Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.mail import JiniPath, MailSendError, NotificationAction, NotificationTitle
from jini.organisation.models import Department, PersonProfile
from jini.policies.bootstrap import (
    ReviewOutcome,
    RunStatus,
    eligible_reviewers,
    may_review,
    run_status,
)

logger = logging.getLogger("jini.bootstrap")

router = APIRouter(tags=["bootstrap"])
DB = Annotated[Session, Depends(db_session, scope="function")]
REVIEW_PAGE = "/initialisation"
NOT_FOUND = {"code": "bootstrap_not_found", "message": "Aucune initialisation à examiner."}
PASSKEY = {"code": "passkey_required", "message": "Connectez-vous avec votre passkey."}


class ReviewedFunction(BaseModel):
    function: str
    department: str | None
    since: date


class ReviewedCapacity(BaseModel):
    capacity: str
    since: date


class ReviewedPerson(BaseModel):
    given_name: str
    family_name: str
    email: str | None
    functions: list[ReviewedFunction]
    capacities: list[ReviewedCapacity]


class BootstrapReviewOut(BaseModel):
    run_id: uuid.UUID
    file_sha256: str
    executed_at: datetime
    status: RunStatus
    # Réponse de la personne connectée : aucune, confirmée, contestée.
    my_review: ReviewOutcome | None
    can_review: bool
    people: list[ReviewedPerson]


class ReviewIn(BaseModel):
    run_id: uuid.UUID


class ContestIn(ReviewIn):
    reason: str = Field(min_length=3, max_length=MAX_REASON)

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("motif trop court")
        return value


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _reviewable_run(db: Session, user_id: uuid.UUID) -> uuid.UUID:
    """Initialisation en attente ou confirmée dont la personne est Président ou fondateur."""
    run_id = blocking_run(db)
    if run_id is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if user_id not in eligible_reviewers(run_members(db, run_id)):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return run_id


def _people(db: Session, run_id: uuid.UUID) -> list[ReviewedPerson]:
    functions = db.execute(
        select(FunctionAssignment, Department.name)
        .outerjoin(Department, Department.id == FunctionAssignment.department_id)
        .where(FunctionAssignment.bootstrap_run_id == run_id)
        .order_by(FunctionAssignment.started_at)
    ).all()
    capacities = db.scalars(
        select(CapacityAssignment)
        .where(CapacityAssignment.bootstrap_run_id == run_id)
        .order_by(CapacityAssignment.started_at)
    ).all()
    user_ids = {f.user_id for f, _ in functions} | {c.user_id for c in capacities}
    profiles = {
        p.user_id: p
        for p in db.scalars(select(PersonProfile).where(PersonProfile.user_id.in_(user_ids)))
    }
    people = []
    for user_id in user_ids:
        profile = profiles.get(user_id)
        people.append(
            ReviewedPerson(
                given_name=profile.given_name if profile else "",
                family_name=profile.family_name if profile else "",
                email=profile.email if profile else None,
                functions=[
                    ReviewedFunction(function=f.function, department=name, since=_day(f.started_at))
                    for f, name in functions
                    if f.user_id == user_id
                ],
                capacities=[
                    ReviewedCapacity(capacity=c.capacity, since=_day(c.started_at))
                    for c in capacities
                    if c.user_id == user_id
                ],
            )
        )
    return sorted(people, key=lambda p: (p.family_name.lower(), p.given_name.lower()))


def _day(instant: datetime) -> date:
    return instant.astimezone(LIBREVILLE).date()


def _out(db: Session, run_id: uuid.UUID, user_id: uuid.UUID) -> BootstrapReviewOut:
    run = db.get(BootstrapRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    members, reviews = run_members(db, run_id), run_reviews(db, run_id)
    mine = next((r.outcome for r in reviews if r.user_id == user_id), None)
    return BootstrapReviewOut(
        run_id=run_id,
        file_sha256=run.file_sha256.hex(),
        executed_at=run.executed_at,
        status=run_status(members, reviews),
        my_review=mine,
        can_review=may_review(user_id, members, reviews).allowed,
        people=_people(db, run_id),
    )


def _require_passkey(session: CurrentSession) -> None:
    """Les droits de la personne sont en attente : la passkey est exigée ici explicitement."""
    if PASSKEY_AMR not in session.amr:
        raise HTTPException(status_code=403, detail=PASSKEY)


@router.get("/bootstrap/review", response_model=BootstrapReviewOut)
def get_review(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.BOOTSTRAP_REVIEW)],
    db: DB,
) -> BootstrapReviewOut:
    _require_passkey(session)
    run_id = _reviewable_run(db, session.user_id)
    return _out(db, run_id, session.user_id)


def _answer(
    request: Request,
    session: CurrentSession,
    db: Session,
    run_id: uuid.UUID,
    outcome: Literal[ReviewOutcome.CONFIRMED, ReviewOutcome.CONTESTED],
    reason: str | None,
) -> BootstrapReviewOut:
    _require_passkey(session)
    # Une réponse à la fois : le statut ne change pas entre la vérification et l'écriture.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('jini.bootstrap', 0))"))
    current = _reviewable_run(db, session.user_id)
    if current != run_id:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    members, reviews = run_members(db, run_id), run_reviews(db, run_id)
    decision = may_review(session.user_id, members, reviews)
    if not decision.allowed:
        raise HTTPException(
            status_code=409, detail={"code": "bootstrap_review_refused", "message": decision.reason}
        )
    instant = now(request)
    review = BootstrapReview(
        run_id=run_id,
        user_id=session.user_id,
        outcome=outcome.value,
        reason=reason,
        reviewed_at=instant,
    )
    db.add(review)
    db.flush()
    status = run_status(members, run_reviews(db, run_id))
    record_event(
        db,
        category=Category.SECURITY,
        action=f"bootstrap.{outcome.value}",
        actor_id=session.user_id,
        resource_type="bootstrap_run",
        resource_id=run_id,
        occurred_at=instant,
        after={"review_id": review.id, "status": status.value},
        rationale=reason,
        context=_context(request),
    )
    return _out(db, run_id, session.user_id)


@router.post("/bootstrap/review/confirm", response_model=BootstrapReviewOut)
def confirm(
    request: Request,
    body: ReviewIn,
    session: Annotated[
        CurrentSession, requires(Permission.BOOTSTRAP_REVIEW, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> BootstrapReviewOut:
    return _answer(request, session, db, body.run_id, ReviewOutcome.CONFIRMED, None)


@router.post("/bootstrap/review/contest", response_model=BootstrapReviewOut)
def contest(
    request: Request,
    body: ContestIn,
    session: Annotated[
        CurrentSession, requires(Permission.BOOTSTRAP_REVIEW, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> BootstrapReviewOut:
    out = _answer(request, session, db, body.run_id, ReviewOutcome.CONTESTED, body.reason)
    recipients = [
        p.email
        for p in db.scalars(
            select(PersonProfile).where(
                PersonProfile.user_id.in_([m.user_id for m in run_members(db, body.run_id)])
            )
        )
        if p.email
    ]
    # L'alerte part après l'écriture ; la transaction est validée à la fin de la requête.
    db.commit()
    sender = request.app.state.mail_sender
    for email in recipients:
        try:
            sender.send(
                (email,),
                NotificationAction(NotificationTitle.BOOTSTRAP_CONTESTED, JiniPath(REVIEW_PAGE)),
            )
        except MailSendError:
            logger.warning("Alerte de contestation non envoyée à un destinataire")
    return out
