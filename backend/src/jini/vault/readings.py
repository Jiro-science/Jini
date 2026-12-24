"""Tâches sur un document du coffre-fort (SPEC §6.H « Actions assignées », #169).

- `GET /api/vault/{id}/readers` : à qui la personne peut demander une lecture (policies.vault) ;
- `POST /api/vault/{id}/readings` : une procédure à lire ou une information, à une ou plusieurs
  personnes, avec une échéance et un message court ;
- `POST /api/vault/readings/{id}/read` : « J'ai lu », après avoir ouvert le document.
Le demandeur voit qui a lu et qui ne l'a pas fait (`readings` de `GET /api/vault`) ; la personne
voit sa tâche dans « À faire pour moi ». Le worker relance 2 jours avant l'échéance, puis prévient
le demandeur quand elle est passée.

Menaces : ouvrir un document par une tâche (refusé : on ne choisit que qui voit déjà le
document, revérifié à la confirmation) ; un responsable qui sollicite hors de son pôle (refusé) ;
voir qui a lu un document qu'on ne voit pas (404, comme un document inconnu) ; confirmer pour un
autre (seule la personne visée confirme) ; « J'ai lu » sans avoir ouvert (refusé). Les tables
sont en ajout seul ; le journal d'audit ne porte que des identifiants.
"""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import Engine, exists, or_, select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.audit.models import AuditEvent
from jini.capital.notify import notify
from jini.dates import EntryDate, local_day
from jini.db.session import db_session
from jini.identity.models import FunctionAssignment, User
from jini.identity.permissions import Permission, requires
from jini.identity.roles import Function
from jini.identity.sessions import CurrentSession, now
from jini.mail import JiniPath, MailSender, NotificationTitle
from jini.organisation.models import PersonProfile
from jini.policies import vault as policy
from jini.policies.common import block
from jini.vault.models import (
    VaultDocument,
    VaultReadingConfirmation,
    VaultReadingNotice,
    VaultReadingRequest,
    VaultReadingTarget,
)
from jini.vault.reading_models import MyReadingOut, ReaderState, ReadingOut
from jini.vault.routes import (
    NOT_FOUND,
    _audiences,
    _context,
    _policy_doc,
    _refused,
    _viewer,
    _viewer_for,
)

router = APIRouter(tags=["vault"])
DB = Annotated[Session, Depends(db_session, scope="function")]
Reader = Annotated[CurrentSession, requires(Permission.VAULT_USE)]
Writer = Annotated[CurrentSession, requires(Permission.VAULT_USE, csrf=True)]
VAULT_PATH = JiniPath("/coffre-fort")
# Échéance la plus lointaine : au-delà, la demande n'a plus de sens.
MAX_DAYS = 180


def headed(db: Session, user_id: uuid.UUID, at: datetime) -> frozenset[uuid.UUID]:
    """Les pôles dont la personne est responsable aujourd'hui."""
    return frozenset(
        d
        for d in db.scalars(
            select(FunctionAssignment.department_id).where(
                FunctionAssignment.user_id == user_id,
                FunctionAssignment.function == Function.DEPARTMENT_HEAD.value,
                FunctionAssignment.started_at <= at,
                or_(FunctionAssignment.ended_at.is_(None), FunctionAssignment.ended_at > at),
            )
        )
        if d is not None
    )


def document_of(db: Session, row: VaultDocument) -> policy.Document:
    audience = _audiences(db, [row.id]).get(row.id, policy.Audience())
    return _policy_doc(row, audience if row.audience_set else None)


def _visible(db: Session, document_id: uuid.UUID, viewer: policy.Viewer) -> VaultDocument:
    row = db.get(VaultDocument, document_id)
    if row is None or not policy.may_see(viewer, document_of(db, row)):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row


def _names(db: Session, ids: set[uuid.UUID] | None = None) -> dict[uuid.UUID, str]:
    query = (
        select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
        .join(User, User.id == PersonProfile.user_id)
        .where(User.status == "active")
    )
    if ids is not None:
        query = query.where(PersonProfile.user_id.in_(ids))
    return {uid: f"{given} {family}" for uid, given, family in db.execute(query)}


# --- Modèles ---


class Candidate(BaseModel):
    id: uuid.UUID
    name: str


class ReadersOut(BaseModel):
    people: list[Candidate]


class ReadingIn(BaseModel):
    kind: Literal["procedure", "information"]
    person_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    due_on: EntryDate
    message: str | None = Field(default=None, max_length=500)


class ReadOut(BaseModel):
    read_at: datetime


# --- Ce que montre la fiche d'un document ---


def readings_for(
    db: Session, me: uuid.UUID, document_ids: list[uuid.UUID]
) -> tuple[dict[uuid.UUID, list[ReadingOut]], dict[uuid.UUID, MyReadingOut]]:
    """Par document visible : les demandes que j'ai faites (qui a lu, qui non), et celle qui
    m'attend encore. Les documents sont déjà filtrés par `may_see`."""
    if not document_ids:
        return {}, {}
    requests = list(
        db.scalars(
            select(VaultReadingRequest)
            .where(VaultReadingRequest.document_id.in_(document_ids))
            .order_by(VaultReadingRequest.requested_at.desc())
        )
    )
    ids = [r.id for r in requests]
    targets: dict[uuid.UUID, list[uuid.UUID]] = {}
    for t in db.scalars(select(VaultReadingTarget).where(VaultReadingTarget.request_id.in_(ids))):
        targets.setdefault(t.request_id, []).append(t.user_id)
    read = {
        (c.request_id, c.user_id): c.confirmed_at
        for c in db.scalars(
            select(VaultReadingConfirmation).where(VaultReadingConfirmation.request_id.in_(ids))
        )
    }
    people = {u for users in targets.values() for u in users} | {r.requested_by for r in requests}
    names = _names(db, people)
    mine: dict[uuid.UUID, list[ReadingOut]] = {}
    pending: dict[uuid.UUID, MyReadingOut] = {}
    for r in requests:
        if r.requested_by == me:
            mine.setdefault(r.document_id, []).append(
                ReadingOut(
                    id=r.id,
                    kind=r.kind,
                    due_on=r.due_on,
                    message=r.message,
                    requested_at=r.requested_at,
                    people=sorted(
                        (
                            ReaderState(
                                name=names.get(u, "Ancien compte"), read_at=read.get((r.id, u))
                            )
                            for u in targets.get(r.id, [])
                        ),
                        key=lambda p: (p.read_at is not None, p.name),
                    ),
                )
            )
        if me in targets.get(r.id, []) and (r.id, me) not in read and r.document_id not in pending:
            pending[r.document_id] = MyReadingOut(
                id=r.id,
                kind=r.kind,
                due_on=r.due_on,
                message=r.message,
                requested_by=names.get(r.requested_by, "Ancien compte"),
            )
    return mine, pending


def may_ask(viewer: policy.Viewer, row: VaultDocument) -> bool:
    """Peut demander une lecture sur ce document à quelqu'un (le bouton de la fiche)."""
    return bool(viewer.roles & {"president", "finance", "department_head"}) or (
        viewer.id == row.added_by
    )


# --- Routes ---


@router.get("/vault/{document_id}/readers", response_model=ReadersOut)
def readers(request: Request, document_id: uuid.UUID, session: Reader, db: DB) -> ReadersOut:
    """Les personnes à qui je peux demander de lire ce document."""
    at = now(request)
    me = _viewer(db, session, at)
    row = _visible(db, document_id, me)
    document, mine = document_of(db, row), headed(db, session.user_id, at)
    people = [
        Candidate(id=uid, name=name)
        for uid, name in sorted(_names(db).items(), key=lambda item: item[1])
        if policy.may_request_reading(me, mine, document, _viewer_for(db, uid, at)).allowed
    ]
    return ReadersOut(people=people)


@router.post("/vault/{document_id}/readings", response_model=ReadingOut, status_code=201)
def request_reading(
    request: Request, document_id: uuid.UUID, body: ReadingIn, session: Writer, db: DB
) -> ReadingOut:
    at = now(request)
    me = _viewer(db, session, at)
    row = _visible(db, document_id, me)
    if not local_day(at) <= body.due_on <= local_day(at) + timedelta(days=MAX_DAYS):
        raise _refused(
            422, "reading_due_invalid", f"Échéance entre aujourd'hui et {MAX_DAYS} jours."
        )
    wanted = set(body.person_ids)
    if len(wanted) != len(body.person_ids):
        raise _refused(422, "reading_person_twice", "Une personne est choisie deux fois.")
    known = set(db.scalars(select(User.id).where(User.id.in_(wanted), User.status == "active")))
    document, mine = document_of(db, row), headed(db, session.user_id, at)
    for uid in body.person_ids:
        decision = (
            policy.may_request_reading(me, mine, document, _viewer_for(db, uid, at))
            if uid in known
            else block("Personne inconnue")
        )
        if not decision.allowed:
            raise _refused(403, "reading_refused", decision.reason or "Demande refusée.")
    message = (body.message or "").strip() or None
    reading = VaultReadingRequest(
        document_id=row.id,
        kind=body.kind,
        message=message,
        due_on=body.due_on,
        requested_by=session.user_id,
        requested_at=at,
    )
    db.add(reading)
    db.flush()
    for uid in body.person_ids:
        db.add(VaultReadingTarget(request_id=reading.id, user_id=uid))
    record_event(
        db,
        category=Category.BUSINESS,
        action="vault.reading_requested",
        actor_id=session.user_id,
        resource_type="vault_reading_request",
        resource_id=reading.id,
        occurred_at=at,
        after={"document_id": row.id, "kind": body.kind, "people": len(body.person_ids)},
        context=_context(request),
    )
    notify(
        db,
        request.app.state.mail_sender,
        wanted,
        NotificationTitle.READING_REQUESTED,
        path=VAULT_PATH,
    )
    names = _names(db, wanted)
    return ReadingOut(
        id=reading.id,
        kind=reading.kind,
        due_on=reading.due_on,
        message=reading.message,
        requested_at=at,
        people=sorted(
            (ReaderState(name=names.get(u, "Ancien compte"), read_at=None) for u in wanted),
            key=lambda p: p.name,
        ),
    )


@router.post("/vault/readings/{request_id}/read", response_model=ReadOut)
def confirm_read(request: Request, request_id: uuid.UUID, session: Writer, db: DB) -> ReadOut:
    """« J'ai lu » : la personne visée, qui voit toujours le document et l'a ouvert depuis la
    demande. Une seule confirmation, jamais retirée."""
    at = now(request)
    reading = db.get(VaultReadingRequest, request_id)
    target = (
        db.get(VaultReadingTarget, (request_id, session.user_id)) if reading is not None else None
    )
    if reading is None or target is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    _visible(db, reading.document_id, _viewer(db, session, at))
    done = db.get(VaultReadingConfirmation, (request_id, session.user_id))
    if done is not None:
        return ReadOut(read_at=done.confirmed_at)
    opened = db.scalar(
        select(
            exists().where(
                AuditEvent.action == "vault.consulted",
                AuditEvent.actor_id == session.user_id,
                AuditEvent.resource_id == reading.document_id,
                AuditEvent.occurred_at >= reading.requested_at,
            )
        )
    )
    if not opened:
        raise _refused(409, "reading_not_opened", "Ouvrez d'abord le document.")
    db.add(
        VaultReadingConfirmation(request_id=request_id, user_id=session.user_id, confirmed_at=at)
    )
    record_event(
        db,
        category=Category.BUSINESS,
        action="vault.reading_confirmed",
        actor_id=session.user_id,
        resource_type="vault_reading_request",
        resource_id=request_id,
        occurred_at=at,
        after={"document_id": reading.document_id},
        context=_context(request),
    )
    return ReadOut(read_at=at)


# --- « À faire pour moi » et relances ---


def pending_for(db: Session, me: uuid.UUID) -> list[tuple[uuid.UUID, uuid.UUID, date]]:
    """(demande, document, échéance) des lectures qui m'attendent encore."""
    confirmed = exists().where(
        VaultReadingConfirmation.request_id == VaultReadingTarget.request_id,
        VaultReadingConfirmation.user_id == VaultReadingTarget.user_id,
    )
    return [
        (rid, doc, due)
        for rid, doc, due in db.execute(
            select(
                VaultReadingRequest.id, VaultReadingRequest.document_id, VaultReadingRequest.due_on
            )
            .join(VaultReadingTarget, VaultReadingTarget.request_id == VaultReadingRequest.id)
            .where(VaultReadingTarget.user_id == me, ~confirmed)
            .order_by(VaultReadingRequest.due_on)
        )
    ]


def follow_up_readings(engine: Engine, sender: MailSender, at: datetime) -> int:
    """Chaque jour : relance de la personne dans les derniers jours, puis avis au demandeur une
    fois l'échéance passée ; une seule fois chacun, jamais pour un document qu'elle ne voit plus."""
    today, sent = local_day(at), 0
    with Session(engine) as db, db.begin():
        done = {(n.request_id, n.user_id, n.kind) for n in db.scalars(select(VaultReadingNotice))}
        read = {(c.request_id, c.user_id) for c in db.scalars(select(VaultReadingConfirmation))}
        remind: set[uuid.UUID] = set()
        overdue: set[uuid.UUID] = set()
        rows = db.execute(
            select(VaultReadingRequest, VaultReadingTarget.user_id).join(
                VaultReadingTarget, VaultReadingTarget.request_id == VaultReadingRequest.id
            )
        ).all()
        for reading, uid in rows:
            step = policy.reading_follow_up(reading.due_on, today, (reading.id, uid) in read)
            if step is None:
                continue
            who = uid if step == "remind" else reading.requested_by
            if (reading.id, who, step) in done:
                continue
            row = db.get(VaultDocument, reading.document_id)
            if row is None or not policy.may_see(_viewer_for(db, uid, at), document_of(db, row)):
                continue
            db.add(VaultReadingNotice(request_id=reading.id, user_id=who, kind=step, sent_at=at))
            done.add((reading.id, who, step))
            (remind if step == "remind" else overdue).add(who)
        db.flush()
        sent += notify(db, sender, remind, NotificationTitle.READING_REMINDER, path=VAULT_PATH)
        sent += notify(db, sender, overdue, NotificationTitle.READING_OVERDUE, path=VAULT_PATH)
    return sent


def due_at(day: date) -> datetime:
    return datetime.combine(day, time(), tzinfo=UTC)
