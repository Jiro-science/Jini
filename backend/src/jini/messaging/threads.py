"""Anciennes réponses rangées sous un message de canal (ADR-0060) : lues, jamais plus écrites.

Elles s'affichent dans la discussion, à leur place, avec le message d'origine cité. Reste ici ce que
le fil d'activité en déduit, 30 jours au plus : qui suivait un fil (l'auteur du premier message, qui
y a répondu, qui y est mentionné en personne) et jusqu'où il l'avait lu.
"""

import uuid

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.orm import Session, aliased

from jini.messaging.models import Mention, Message, ThreadState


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


def read_until(db: Session, me: uuid.UUID, roots: set[uuid.UUID]) -> dict[uuid.UUID, int]:
    return {
        root: seq
        for root, seq in db.execute(
            select(ThreadState.root_id, ThreadState.read_until).where(
                ThreadState.user_id == me, ThreadState.root_id.in_(roots)
            )
        )
    }
