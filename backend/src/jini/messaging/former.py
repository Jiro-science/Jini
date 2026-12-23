"""Ce qui se relit sans pouvoir y écrire : un groupe quitté, et l'historique d'une conversation à
deux partagé avec un groupe (ADR-0054).

Historique partagé, menaces : lire ce qui suit le partage (borne prise sous verrou, texte d'alors
même corrigé depuis) ; le lire après avoir quitté le groupe, ou quand on y est arrivé sans
l'historique (`may_read_shared`) ; y répondre ou y réagir (aucune autre route ne l'ouvre).

Groupe quitté (ADR-0053) : pendant 30 jours, une personne relit ce qui s'est écrit pendant
qu'elle y était, et peut le signaler. Rien d'autre.

Menaces : lire ce qui suit son départ (bornes prises sous le verrou du départ : numéro du dernier
message, nom du groupe, texte d'alors même corrigé depuis) ; lire ce qui précède son arrivée, même
si l'historique lui était ouvert quand elle y était ; écrire, réagir ou voter (aucune autre route
ne connaît ces messages) ; y lire l'activité du groupe (ni participants, ni réactions, ni votes, ni
lectures).
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from jini.identity.sessions import CurrentSession, now
from jini.messaging import cards, polls, service
from jini.messaging.access import DB, Reader, cipher, conversation, refused, reveal, reveal_title
from jini.messaging.models import Attachment, Conversation, Message
from jini.policies import messaging as policy

router = APIRouter(prefix="/messaging", tags=["messaging"])
PAGE = 50
Before = Annotated[int | None, Field(ge=0, le=2**63 - 1)]


class FormerGroup(BaseModel):
    id: uuid.UUID
    name: str
    left_at: datetime
    until: datetime


class FormerFile(BaseModel):
    id: uuid.UUID
    name: str


class FormerMessage(BaseModel):
    id: uuid.UUID
    seq: int
    author_id: uuid.UUID
    forwarded_author: uuid.UUID | None
    title: str | None
    body: str | None
    deleted: bool
    at: datetime
    attachments: list[FormerFile]
    card: cards.CardOut | None
    # Choix d'un sondage, sans les réponses.
    options: list[str]


class FormerPage(BaseModel):
    messages: list[FormerMessage]
    has_older: bool


def groups(db: Session, me: policy.Person, at: datetime) -> list[FormerGroup]:
    return [
        FormerGroup(
            id=p.id,
            name=p.left_name or "Groupe",
            left_at=p.left_at,
            until=p.left_at + policy.FORMER_ACCESS,
        )
        for p in service.former_passages(db, me, at)
        if p.left_at is not None
    ]


def authors(db: Session, me: policy.Person, at: datetime) -> set[uuid.UUID]:
    """Auteurs de ce qu'elle peut relire : leur nom reste utile, même partis."""
    found: set[uuid.UUID] = set()
    for p in service.former_passages(db, me, at):
        found |= set(
            db.scalars(
                select(Message.author_id)
                .where(
                    Message.conversation_id == p.conversation_id,
                    Message.seq > p.joined_seq,
                    Message.seq <= p.left_seq,
                )
                .distinct()
            )
        )
    return found


@router.get("/former/{passage_id}", response_model=FormerPage)
def read_former(
    request: Request,
    passage_id: uuid.UUID,
    session: Reader,
    db: DB,
    before: Before = None,
) -> FormerPage:
    at = now(request)
    me = service.person(db, session.user_id, at)
    passage = next((p for p in service.former_passages(db, me, at) if p.id == passage_id), None)
    if passage is None or passage.left_at is None:
        raise refused(404, "conversation_not_found", "Conversation introuvable.")
    query = select(Message).where(
        Message.conversation_id == passage.conversation_id,
        Message.seq > passage.joined_seq,
        Message.seq <= passage.left_seq,
    )
    return _page(request, db, session, query, before, passage.left_at)


def shared_source(db: Session, me: policy.Person, seen: service.Seen) -> Conversation | None:
    """Conversation à deux dont cette personne lit l'historique dans ce groupe."""
    if seen.row.shared_from is None or not policy.may_read_shared(
        me, seen.rule, hidden_until=seen.hidden_until
    ):
        return None
    return db.get(Conversation, seen.row.shared_from)


@router.get("/conversations/{conversation_id}/shared", response_model=FormerPage)
def read_shared(
    request: Request, conversation_id: uuid.UUID, session: Reader, db: DB, before: Before = None
) -> FormerPage:
    me = service.person(db, session.user_id, now(request))
    seen = conversation(db, me, conversation_id)
    source = shared_source(db, me, seen)
    if source is None:
        raise refused(404, "conversation_not_found", "Conversation introuvable.")
    query = select(Message).where(
        Message.conversation_id == source.id, Message.seq <= seen.row.shared_until
    )
    return _page(request, db, session, query, before, seen.row.created_at)


def _page(
    request: Request,
    db: Session,
    session: CurrentSession,
    query: Select[Message],
    before: int | None,
    then_at: datetime,
) -> FormerPage:
    """Les messages choisis, avec leur texte à l'instant `then_at`."""
    box = cipher(request)
    if before is not None:
        query = query.where(Message.seq < before)
    found = db.scalars(query.order_by(Message.seq.desc()).limit(PAGE + 1)).all()
    rows = list(reversed(found[:PAGE]))
    ids = [m.id for m in rows]
    then = service.texts_at(db, ids, then_at)
    shown = {m.id for m in rows if m.deleted_at is None}
    files: dict[uuid.UUID, list[FormerFile]] = {}
    for f in db.scalars(
        select(Attachment).where(Attachment.message_id.in_(shown), Attachment.erased_at.is_(None))
    ):
        if f.message_id is not None:
            files.setdefault(f.message_id, []).append(
                FormerFile(id=f.id, name=reveal(box, f.name, f.id) or "Fichier")
            )
    copied = [m.forwarded_from for m in rows if m.forwarded_from]
    origins: dict[uuid.UUID, uuid.UUID] = {
        mid: author
        for mid, author in db.execute(
            select(Message.id, Message.author_id).where(Message.id.in_(copied))
        )
    }
    refs = {
        m.id: (m.card_kind, m.card_id) for m in rows if m.id in shown and m.card_kind and m.card_id
    }
    contents = cards.visible(request, db, session, refs.values())
    asked = polls.polls_of(db, box, list(shown), now(request))
    return FormerPage(
        messages=[
            FormerMessage(
                id=m.id,
                seq=m.seq,
                author_id=m.author_id,
                forwarded_author=origins.get(m.forwarded_from)
                if m.forwarded_from and m.id in shown
                else None,
                title=reveal_title(box, then.get(m.id, m).title, m.id) if m.id in shown else None,
                body=reveal(box, then.get(m.id, m).body, m.id) if m.id in shown else None,
                deleted=m.id not in shown,
                at=m.created_at,
                attachments=files.get(m.id, []),
                card=cards.CardOut(content=contents.get(refs[m.id])) if m.id in refs else None,
                options=[o.label for o in asked[m.id].options] if m.id in asked else [],
            )
            for m in rows
        ],
        has_older=len(found) > PAGE,
    )
