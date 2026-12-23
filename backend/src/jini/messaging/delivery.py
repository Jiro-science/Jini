"""Un message vient d'être écrit : par une route, ou par le worker à l'heure choisie (#195)."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from jini.messaging import push, service, threads
from jini.messaging.access import FORMER, headed, names, title_of
from jini.messaging.cipher import Cipher
from jini.messaging.models import Mention, Message

PRIORITY_LABELS = {"important": "Important", "urgent": "Urgent"}


@dataclass(frozen=True)
class Notice:
    """Ce que montre la notification d'un message."""

    message_id: uuid.UUID
    title: str
    preview: str


def mention(db: Session, seen: service.Seen, row: Message, body: str, at: datetime) -> None:
    """Seuls les lecteurs sont mentionnés : une mention ne révèle rien à un tiers. Le droit de
    prévenir tout le monde se vérifie avant (`service.may_call`)."""
    named, called = service.mentioned(body), service.calls(body)
    if not named and not called:
        return
    readers = service.readers(db, seen.row.id, at)
    for uid in named & readers:
        # En personne : l'emporte sur une mention de tous déjà notée.
        db.execute(
            insert(Mention)
            .values(message_id=row.id, user_id=uid)
            .on_conflict_do_update(
                index_elements=[Mention.message_id, Mention.user_id], set_={"everyone": False}
            )
        )
    for uid in readers - named - {row.author_id} if called else set():
        db.execute(
            insert(Mention)
            .values(message_id=row.id, user_id=uid, everyone=True)
            .on_conflict_do_nothing()
        )


def announce(db: Session, box: Cipher, seen: service.Seen, row: Message, body: str) -> Notice:
    """Lu par son auteur, annoncé aux pages ouvertes ; la notification part après la validation."""
    where = {}
    if row.thread_id is None:
        service.set_state(db, seen.row.id, row.author_id, read_until=row.seq, unread=False)
    else:
        threads.mark_read(db, row.author_id, row.thread_id, row.seq)
        where = {"thread": str(row.thread_id)}
    service.announce(db, "message", seen.row.id, by=row.author_id, **where)
    db.flush()
    known = names(db)
    author = known.get(row.author_id, FORMER)
    # Un groupe sans nom : le même titre part à tous, donc sans prénoms.
    title = author if seen.row.kind == "direct" else f"{author} · {seen.row.name or 'Groupe'}"
    if row.priority in PRIORITY_LABELS:
        title = f"{PRIORITY_LABELS[row.priority]} · {title}"
    # Une carte ne montre rien de la fiche : la notification part à des droits différents.
    empty = "Élément de Jini partagé" if row.card_kind else "Fichier joint"
    # Le sujet, ou celui sous lequel on répond.
    topic = row if row.thread_id is None else db.get(Message, row.thread_id)
    subject = title_of(box, topic) if topic else None
    return Notice(row.id, title, push.plain(headed(subject, body or empty), known))
