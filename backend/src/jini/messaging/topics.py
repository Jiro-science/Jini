"""Sujets avec titre d'un canal et lignes de rappel (SPEC §6.L, ADR-0054, #222).

Rien n'est enregistré ici : le bandeau, la liste et les rappels se **calculent** à partir des
messages. Un sujet est un message de premier niveau qui a un titre ; ses réponses sont un fil.

Menaces : apprendre un titre d'un canal qu'on ne lit pas (404 de `conversation`, comme pour ses
messages, et rien avant l'historique caché) ; garder le début d'une réponse supprimée (calculé à
chaque lecture, les messages supprimés en sortent).
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jini.identity.sessions import now
from jini.messaging import service, threads
from jini.messaging.access import DB, Reader, body_of, check, cipher, conversation, names, title_of
from jini.messaging.cipher import Cipher
from jini.messaging.models import Message
from jini.messaging.push import plain
from jini.policies import messaging as policy

router = APIRouter(prefix="/messaging", tags=["messaging"])
# Sujets du bandeau, sujets de la liste complète, rappels par page : les plus récents.
ACTIVE, ALL, NOTICES = 20, 500, 100


class TopicOut(BaseModel):
    message_id: uuid.UUID
    title: str
    author_id: uuid.UUID
    at: datetime
    # Le sujet ou sa dernière réponse.
    last_at: datetime
    replies: int
    # Réponses non lues, pour qui suit le fil.
    unread: int


class TopicList(BaseModel):
    topics: list[TopicOut]
    # Faux : les plus anciens ne sont pas dans la liste.
    complete: bool


class ReplyNotice(BaseModel):
    """« Hortense a répondu dans … » : les réponses à un même message dans une même heure."""

    # Fil et heure : la même ligne, quand une réponse s'y ajoute.
    key: str
    # Dernière réponse du groupe : c'est à sa place que la ligne se montre.
    message_id: uuid.UUID
    seq: int
    at: datetime
    author_id: uuid.UUID
    excerpt: str
    replies: int
    thread_id: uuid.UUID
    # Titre du sujet ; sinon le début du message, vide s'il est supprimé.
    title: str | None
    about: str | None


def topics(
    db: Session,
    box: Cipher,
    me: uuid.UUID,
    seen: service.Seen,
    limit: int,
    since: datetime | None = None,
) -> tuple[list[TopicOut], bool]:
    """Les sujets, par dernière activité ; vrai si aucun ne manque."""
    rows = {
        m.id: m
        for m in db.scalars(
            select(Message).where(
                Message.conversation_id == seen.row.id,
                Message.title.is_not(None),
                Message.deleted_at.is_(None),
                Message.seq > seen.hidden_until,
            )
        )
    }
    opened = threads.summaries(db, me, list(rows))
    last = {i: opened[i].last_at if i in opened else m.created_at for i, m in rows.items()}
    kept = [i for i in rows if since is None or last[i] > since]
    kept.sort(key=lambda i: last[i], reverse=True)
    return [
        TopicOut(
            message_id=i,
            title=title_of(box, rows[i]) or "Titre illisible",
            author_id=rows[i].author_id,
            at=rows[i].created_at,
            last_at=last[i],
            replies=opened[i].replies if i in opened else 0,
            unread=opened[i].unread if i in opened else 0,
        )
        for i in kept[:limit]
    ], len(kept) <= limit


def notices(
    db: Session, box: Cipher, seen: service.Seen, after: int, until: int | None
) -> list[ReplyNotice]:
    """Les lignes de rappel dont la place est après `after`, et jusqu'à `until`."""
    hour = func.date_trunc("hour", Message.created_at)
    last = func.max(Message.seq)
    found = db.execute(
        select(Message.thread_id, hour, func.count(), last)
        .where(
            Message.conversation_id == seen.row.id,
            Message.thread_id.is_not(None),
            Message.deleted_at.is_(None),
            Message.seq > seen.hidden_until,
        )
        .group_by(Message.thread_id, hour)
        .having(last > after, *([last <= until] if until is not None else []))
        .order_by(last.desc())
        .limit(NOTICES)
    ).all()
    if not found:
        return []
    replies = {
        m.seq: m for m in db.scalars(select(Message).where(Message.seq.in_(r[3] for r in found)))
    }
    roots = {
        m.id: m for m in db.scalars(select(Message).where(Message.id.in_({r[0] for r in found})))
    }
    known = names(db)

    def text(row: Message) -> str:
        return plain(body_of(box, row) or "", known) or (
            "Élément de Jini" if row.card_kind else "Fichier joint"
        )

    out = []
    for root_id, at, count, seq in reversed(found):
        reply, root = replies[seq], roots[root_id]
        gone = root.deleted_at is not None
        out.append(
            ReplyNotice(
                key=f"{root_id}:{at:%Y%m%d%H}",
                message_id=reply.id,
                seq=seq,
                at=reply.created_at,
                author_id=reply.author_id,
                excerpt=text(reply),
                replies=count,
                thread_id=root_id,
                title=title_of(box, root),
                about=None if gone else text(root),
            )
        )
    return out


@router.get("/conversations/{conversation_id}/topics", response_model=TopicList)
def all_topics(request: Request, conversation_id: uuid.UUID, session: Reader, db: DB) -> TopicList:
    """« Tous les sujets » ; la recherche se fait dans la page, sur les titres reçus."""
    me = service.person(db, session.user_id, now(request))
    seen = conversation(db, me, conversation_id)
    check(policy.may_open_thread(seen.rule))
    found, complete = topics(db, cipher(request), me.id, seen, ALL)
    return TopicList(topics=found, complete=complete)
