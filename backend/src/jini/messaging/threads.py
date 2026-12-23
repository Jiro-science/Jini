"""Fils de discussion d'un canal (SPEC §6.L, #193) : réponses rattachées à un message, à part du
canal. Un fil a exactement les lecteurs de son canal : aucune règle de lecture ne lui est propre.

**Suivre** un fil ne s'enregistre pas : l'auteur du premier message, qui y a répondu, qui y est
mentionné en personne (@canal n'abonne pas tout le canal). Ce sont les seules personnes pour qui il
compte comme non lu ou qu'il prévient.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from jini.messaging.models import Mention, Message, ThreadState


@dataclass(frozen=True)
class Thread:
    root: uuid.UUID
    conversation: uuid.UUID
    replies: int
    last_at: datetime
    # Pour une personne qui suit le fil ; 0 pour les autres.
    unread: int = 0
    mentions: int = 0


def followed_by(me: uuid.UUID, root: type[Message]) -> ColumnElement[bool]:
    said, called = aliased(Message), aliased(Message)
    return or_(
        root.author_id == me,
        select(said.id).where(said.thread_id == root.id, said.author_id == me).exists(),
        select(called.id)
        .join(Mention, Mention.message_id == called.id)
        .where(called.thread_id == root.id, Mention.user_id == me, ~Mention.everyone)
        .exists(),
    )


def followers(db: Session, root_id: uuid.UUID) -> set[uuid.UUID]:
    in_thread = or_(Message.id == root_id, Message.thread_id == root_id)
    return {
        *db.scalars(select(Message.author_id).where(in_thread)),
        *db.scalars(
            select(Mention.user_id)
            .join(Message, Message.id == Mention.message_id)
            .where(Message.thread_id == root_id, ~Mention.everyone)
        ),
    }


def summaries(db: Session, me: uuid.UUID, roots: Sequence[uuid.UUID]) -> dict[uuid.UUID, Thread]:
    """Les fils ouverts sous ces messages ; un message sans réponse n'y est pas."""
    if not roots:
        return {}
    return _threads(db, me, Message.thread_id.in_(roots))


def unread(db: Session, me: uuid.UUID, conversations: Sequence[uuid.UUID]) -> list[Thread]:
    """Les fils suivis par la personne qui ont une nouveauté."""
    found = _threads(db, me, Message.conversation_id.in_(conversations))
    return [t for t in found.values() if t.unread]


def followed(db: Session, me: uuid.UUID, conversation: uuid.UUID, limit: int) -> list[Thread]:
    root = aliased(Message)
    ids = db.scalars(
        select(root.id).where(root.conversation_id == conversation, followed_by(me, root))
    ).all()
    mine = sorted(summaries(db, me, ids).values(), key=lambda t: t.last_at, reverse=True)
    return sorted(mine[:limit], key=lambda t: t.unread == 0)


def _threads(db: Session, me: uuid.UUID, where: ColumnElement[bool]) -> dict[uuid.UUID, Thread]:
    root = aliased(Message)
    new = and_(
        followed_by(me, root),
        Message.author_id != me,
        Message.seq > func.coalesce(ThreadState.read_until, 0),
    )
    rows = db.execute(
        select(
            root.id,
            Message.conversation_id,
            func.count(),
            func.max(Message.created_at),
            func.count().filter(new),
            func.count(Mention.user_id).filter(new),
        )
        .join(root, root.id == Message.thread_id)
        .outerjoin(
            ThreadState, and_(ThreadState.root_id == Message.thread_id, ThreadState.user_id == me)
        )
        .outerjoin(Mention, and_(Mention.message_id == Message.id, Mention.user_id == me))
        .where(Message.thread_id.is_not(None), Message.deleted_at.is_(None), where)
        .group_by(root.id, Message.conversation_id)
    )
    return {row[0]: Thread(row[0], row[1], row[2], row[3], row[4], row[5]) for row in rows}


def repliers(
    db: Session, roots: Sequence[uuid.UUID], count: int
) -> dict[uuid.UUID, list[uuid.UUID]]:
    """Les dernières personnes qui ont répondu sous chaque message."""
    found: dict[uuid.UUID, list[uuid.UUID]] = {}
    for root, author in db.execute(
        select(Message.thread_id, Message.author_id)
        .where(Message.thread_id.in_(roots), Message.deleted_at.is_(None))
        .group_by(Message.thread_id, Message.author_id)
        .order_by(func.max(Message.seq).desc())
    ):
        if root is not None and len(people := found.setdefault(root, [])) < count:
            people.append(author)
    return found


def latest(
    db: Session, roots: Sequence[uuid.UUID], count: int, hidden_until: int
) -> Sequence[Message]:
    """Les `count` dernières réponses de chaque fil, de la plus ancienne à la plus récente."""
    ranked = (
        select(
            Message.id,
            func.row_number()
            .over(partition_by=Message.thread_id, order_by=Message.seq.desc())
            .label("rank"),
        )
        .where(
            Message.thread_id.in_(roots),
            Message.deleted_at.is_(None),
            Message.seq > hidden_until,
        )
        .subquery()
    )
    return db.scalars(
        select(Message)
        .join(ranked, ranked.c.id == Message.id)
        .where(ranked.c.rank <= count)
        .order_by(Message.seq)
    ).all()


def read_until(db: Session, me: uuid.UUID, roots: set[uuid.UUID]) -> dict[uuid.UUID, int]:
    return {
        root: seq
        for root, seq in db.execute(
            select(ThreadState.root_id, ThreadState.read_until).where(
                ThreadState.user_id == me, ThreadState.root_id.in_(roots)
            )
        )
    }


def mark_read(db: Session, me: uuid.UUID, root_id: uuid.UUID, seq: int) -> None:
    last = db.scalar(select(func.max(Message.seq)).where(Message.thread_id == root_id)) or 0
    statement = insert(ThreadState).values(root_id=root_id, user_id=me, read_until=min(seq, last))
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[ThreadState.root_id, ThreadState.user_id],
            # La lecture ne recule jamais.
            set_={
                "read_until": func.greatest(ThreadState.read_until, statement.excluded.read_until)
            },
        )
    )
