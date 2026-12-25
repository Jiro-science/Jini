"""Coches et « Vu par » (SPEC §6.L, ADR-0063).

Deux nombres suffisent aux coches : jusqu'où **tous** les autres ont reçu, et jusqu'où tous ont lu.
Ils ne disent de personne en particulier. Qui a lu, et quand, n'est dit qu'à l'auteur du message.
« Vu » est réciproque : qui l'a coupé n'est nommé nulle part, n'est pas attendu, et ne voit rien
des autres.
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jini.db.session import db_session
from jini.identity.models import User
from jini.identity.sessions import now
from jini.messaging import service
from jini.messaging.access import Reader, conversation, hub, message, refused
from jini.messaging.models import (
    Conversation,
    ConversationState,
    Message,
    MessageRead,
    MessagingPreference,
    Participant,
    TeamMember,
)

router = APIRouter(prefix="/messaging", tags=["messaging"])
DB = Annotated[Session, Depends(db_session, scope="function")]


def silent(db: Session, among: set[uuid.UUID]) -> set[uuid.UUID]:
    """Ceux qui ne disent pas ce qu'ils lisent."""
    return set(
        db.scalars(
            select(MessagingPreference.user_id).where(
                MessagingPreference.user_id.in_(among), ~MessagingPreference.read_receipts
            )
        )
    )


def _start(db: Session, row: Conversation, people: set[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Dernier message écrit avant l'arrivée de chacun : on n'attend pas qu'il le lise."""
    if not people:
        return {}
    if row.kind != "channel":
        return {
            uid: seq or 0
            for uid, seq in db.execute(
                select(Participant.user_id, Participant.joined_seq).where(
                    Participant.conversation_id == row.id,
                    Participant.user_id.in_(people),
                    Participant.left_at.is_(None),
                )
            )
        }
    since = (
        select(User.id, func.coalesce(func.max(TeamMember.added_at), User.created_at).label("at"))
        .outerjoin(
            TeamMember, (TeamMember.user_id == User.id) & (TeamMember.team_id == row.team_id)
        )
        .where(User.id.in_(people))
        .group_by(User.id)
        .subquery()
    )
    last = (
        select(func.max(Message.seq))
        .where(Message.conversation_id == row.id, Message.created_at < since.c.at)
        .scalar_subquery()
    )
    return {uid: until or 0 for uid, until in db.execute(select(since.c.id, last))}


def read_by(db: Session, row: Conversation, people: set[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Jusqu'où chacun a vraiment lu. Pas `ConversationState` : un canal qu'on découvre y commence
    « tout lu »."""
    found = {
        uid: until or 0
        for uid, until in db.execute(
            select(MessageRead.user_id, func.max(MessageRead.read_until))
            .where(MessageRead.conversation_id == row.id, MessageRead.user_id.in_(people))
            .group_by(MessageRead.user_id)
        )
    }
    return found | _start(db, row, people - set(found))


def mark(db: Session, row: Conversation, reader: uuid.UUID, until: int, at: datetime) -> None:
    """Lu jusqu'ici. Les auteurs de ce qui vient d'être lu, eux seuls, en sont prévenus : dans un
    canal de cent personnes, prévenir tout le monde ferait dix mille relectures."""
    service.set_state(db, row.id, reader, read_until=until, unread=False)
    if silent(db, {reader}):
        return
    before = read_by(db, row, {reader}).get(reader, 0)
    if until <= before:
        return
    db.add(
        MessageRead(
            conversation_id=row.id,
            user_id=reader,
            read_from=before,
            read_until=until,
            read_at=at,
        )
    )
    authors = set(
        db.scalars(
            select(Message.author_id)
            .where(
                Message.conversation_id == row.id,
                Message.seq > before,
                Message.seq <= until,
                Message.author_id != reader,
            )
            .distinct()
        )
    )
    if not authors:
        return
    for author in service.readers(db, row.id, at, frozenset(authors)) - silent(db, authors):
        service.announce_to(db, "read", author, conversation=str(row.id))


def resume(db: Session, reader: uuid.UUID) -> None:
    """« Vu » remis : ce qui a été lu entre-temps compte dans les coches, sans être montré."""
    last = (
        select(func.max(MessageRead.read_until))
        .where(
            MessageRead.conversation_id == ConversationState.conversation_id,
            MessageRead.user_id == reader,
        )
        .correlate(ConversationState)
        .scalar_subquery()
    )
    for conversation_id, until, before in db.execute(
        select(
            ConversationState.conversation_id, ConversationState.read_until, func.coalesce(last, 0)
        ).where(ConversationState.user_id == reader)
    ).all():
        if until > before:
            db.add(
                MessageRead(
                    conversation_id=conversation_id,
                    user_id=reader,
                    read_from=before,
                    read_until=until,
                    shown=False,
                )
            )


class Receipts(BaseModel):
    # Numéros de message : reçus par tous les autres, lus par tous les autres.
    arrived: int
    read: int


@router.get("/conversations/{conversation_id}/receipts", response_model=Receipts)
def receipts(request: Request, conversation_id: uuid.UUID, session: Reader, db: DB) -> Receipts:
    at = now(request)
    me = service.person(db, session.user_id, at)
    seen = conversation(db, me, conversation_id)
    others = service.readers(db, seen.row.id, at) - {me.id}
    if not others:
        return Receipts(arrived=0, read=0)
    read = {uid: 0 for uid in others} | read_by(db, seen.row, others)
    received = {
        uid: until
        for uid, until in db.execute(
            select(MessagingPreference.user_id, MessagingPreference.received_until).where(
                MessagingPreference.user_id.in_(others)
            )
        )
    }
    last = service.last_seq(db, seen.row.id)
    online = hub(request).online()
    arrived = min(
        last if uid in online else min(last, max(received.get(uid, 0), read[uid])) for uid in others
    )
    without = silent(db, others | {me.id})
    waited = others - without
    everyone = min(read[uid] for uid in waited) if waited and me.id not in without else 0
    return Receipts(arrived=max(arrived, everyone), read=everyone)


class ReaderOut(BaseModel):
    person_id: uuid.UUID
    # Vide après 30 jours : l'heure est effacée.
    read_at: datetime | None


class ReadersOut(BaseModel):
    readers: list[ReaderOut]


@router.get("/messages/{message_id}/readers", response_model=ReadersOut)
def message_readers(request: Request, message_id: uuid.UUID, session: Reader, db: DB) -> ReadersOut:
    """« Vu par », pour l'auteur seulement."""
    at = now(request)
    me = service.person(db, session.user_id, at)
    row, seen = message(db, me, message_id)
    if row.author_id != me.id:
        raise refused(403, "messaging_refused", "Seul l'auteur voit qui a lu son message.")
    others = service.readers(db, seen.row.id, at) - {me.id}
    without = silent(db, others | {me.id})
    if me.id in without:
        return ReadersOut(readers=[])
    found = db.execute(
        select(MessageRead.user_id, func.min(MessageRead.read_at))
        .where(
            MessageRead.conversation_id == seen.row.id,
            MessageRead.read_from < row.seq,
            MessageRead.read_until >= row.seq,
            MessageRead.user_id.in_(others - without),
            MessageRead.shown,
        )
        .group_by(MessageRead.user_id)
        .order_by(func.min(MessageRead.read_at).nulls_last(), MessageRead.user_id)
    )
    return ReadersOut(readers=[ReaderOut(person_id=uid, read_at=when) for uid, when in found])
