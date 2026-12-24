"""Envoyer plus tard et « me le rappeler » (SPEC §6.L, #195), par le worker, chaque minute.

- **Ni perdu ni doublé** : le message écrit et l'état « envoyé » sont dans la même transaction, et
  le message garde l'identifiant de l'envoi prévu. Un arrêt entre les deux n'a donc pas d'effet ;
  un second passage est refusé par la clé primaire.
- **Droits relus à l'heure de l'envoi** : une personne partie, ou retirée de la conversation,
  n'envoie rien.
- Trop en retard (serveur arrêté) : rien ne part, l'auteur décide.
"""

import logging
import uuid
from datetime import datetime

import httpx2 as httpx
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from jini.config import Settings
from jini.messaging import delivery, ownership, push, service
from jini.messaging.access import FORMER, body_of, names, reveal
from jini.messaging.cipher import Cipher
from jini.messaging.models import Message, Reminder, ScheduledMessage
from jini.policies import messaging as policy

logger = logging.getLogger("jini.messaging")

NOT_SENT = {
    "late": "Il a trop de retard. Ouvrez « À venir » pour l'envoyer ou l'annuler.",
    "refused": "Vous ne pouvez plus écrire dans cette conversation.",
    "call": "Vous ne pouvez plus y prévenir tout le monde.",
}


def run(
    engine: Engine,
    settings: Settings,
    at: datetime,
    *,
    transport: httpx.BaseTransport | None = None,
) -> None:
    if settings.message_keys is None:
        return
    box = Cipher(settings.message_keys.get_secret_value())
    with Session(engine) as db:
        messages = db.scalars(
            select(ScheduledMessage.id)
            .where(ScheduledMessage.state == "waiting", ScheduledMessage.send_at <= at)
            .order_by(ScheduledMessage.send_at, ScheduledMessage.created_at)
        ).all()
        reminders = db.execute(
            select(Reminder.user_id, Reminder.message_id).where(
                Reminder.state == "waiting", Reminder.remind_at <= at
            )
        ).all()
    # Chacun dans sa transaction : un envoi en échec n'arrête pas les autres et repassera.
    for identifier in messages:
        try:
            _send(engine, settings, box, identifier, at, transport)
        except Exception:
            logger.exception("Envoi prévu en échec : %s", identifier)
    for user_id, message_id in reminders:
        try:
            _remind(engine, settings, box, user_id, message_id, at, transport)
        except Exception:
            logger.exception("Rappel en échec : %s", message_id)


def _send(
    engine: Engine,
    settings: Settings,
    box: Cipher,
    identifier: uuid.UUID,
    at: datetime,
    transport: httpx.BaseTransport | None,
) -> None:
    notice: delivery.Notice | None = None
    problem: str | None = None
    with Session(engine) as db, db.begin():
        planned = db.scalar(
            select(ScheduledMessage)
            .where(
                ScheduledMessage.id == identifier,
                ScheduledMessage.state == "waiting",
                ScheduledMessage.send_at <= at,
            )
            .with_for_update(skip_locked=True)
        )
        if planned is None:  # Annulé ou déplacé entre-temps, ou pris par un autre passage.
            return
        author = planned.author_id
        me = service.person(db, author, at)
        seen = _open(db, me, planned, at)
        # État et date ensemble : la base refuse l'un sans l'autre.
        if seen is None:
            planned.state, planned.settled_at = "refused", at
            # Une personne partie n'est plus prévenue.
            problem = "refused" if me.roles else None
        elif policy.too_late(planned.send_at, at):
            planned.state, planned.settled_at = "late", at
            problem = "late"
        elif not service.may_call(
            me, seen, body := box.decrypt(planned.body or b"", planned.id).decode()
        ).allowed:
            # Prévenir tout le monde ne lui est plus permis : l'auteur décide.
            planned.state, planned.settled_at = "refused", at
            problem = "call"
        else:
            row = Message(
                id=planned.id,
                conversation_id=planned.conversation_id,
                author_id=author,
                kind="text",
                body=planned.body,
                priority=planned.priority,
                # Prévu avant l'ADR-0060 comme réponse rangée : il cite le message.
                reply_to=planned.thread_id,
                created_at=at,
            )
            db.add(row)
            db.flush()
            delivery.mention(db, seen, row, body, at)
            notice = delivery.announce(db, box, seen, row, body)
            planned.state, planned.body, planned.settled_at = "sent", None, at
        if problem or notice:
            service.announce_person(db, author)
    if notice:
        push.send_message(
            engine,
            settings,
            notice.message_id,
            title=notice.title,
            preview=notice.preview,
            at=at,
            transport=transport,
        )
    elif problem:
        push.send_personal(
            engine,
            settings,
            author,
            title="Message non envoyé",
            preview=NOT_SENT[problem],
            opens=None,
            at=at,
            transport=transport,
        )


def _open(
    db: Session, me: policy.Person, planned: ScheduledMessage, at: datetime
) -> service.Seen | None:
    """La conversation, si l'auteur peut encore y écrire, et lire le message cité."""
    # Verrou d'abord : un départ en cours est pris en compte.
    ownership.before_writing(db, planned.conversation_id, at)
    seen = service.conversation_for(db, me, planned.conversation_id)
    if seen is None or not service.may_write(db, me, seen, at).allowed:
        return None
    if planned.thread_id and service.message_for(db, me, planned.thread_id) is None:
        return None
    return seen


def _remind(
    engine: Engine,
    settings: Settings,
    box: Cipher,
    user_id: uuid.UUID,
    message_id: uuid.UUID,
    at: datetime,
    transport: httpx.BaseTransport | None,
) -> None:
    with Session(engine) as db, db.begin():
        reminder = db.scalar(
            select(Reminder)
            .where(
                Reminder.user_id == user_id,
                Reminder.message_id == message_id,
                Reminder.state == "waiting",
                Reminder.remind_at <= at,
            )
            .with_for_update(skip_locked=True)
        )
        if reminder is None:
            return
        found = service.message_for(db, service.person(db, user_id, at), message_id)
        if found is None or found[0].deleted_at is not None:
            # Message supprimé ou conversation fermée : plus rien à rappeler, sans dire pourquoi.
            reminder.state = "done"
            return
        row = found[0]
        reminder.state = "due"
        known = names(db)
        text = push.plain(body_of(box, row) or "", known) or "Fichier ou élément de Jini"
        preview = f"{known.get(row.author_id, FORMER)} : {text}"
        opens = f"{row.conversation_id}:{row.id}"
        service.announce_person(db, user_id)
    push.send_personal(
        engine,
        settings,
        user_id,
        title="Rappel",
        preview=preview,
        opens=opens,
        at=at,
        transport=transport,
    )


def planned_by(db: Session, me: uuid.UUID) -> list[ScheduledMessage]:
    """Ce qui attend l'heure, ou une décision de son auteur."""
    return list(
        db.scalars(
            select(ScheduledMessage)
            .where(
                ScheduledMessage.author_id == me,
                ScheduledMessage.state.in_(("waiting", "late", "refused")),
            )
            .order_by(ScheduledMessage.send_at, ScheduledMessage.created_at)
        )
    )


def reminders_of(
    db: Session, me: policy.Person, readable: list[service.Seen] | None = None
) -> list[tuple[Reminder, Message]]:
    """Seulement les messages encore lisibles : les droits sont ceux d'aujourd'hui."""
    if readable is None:
        readable = service.visible_conversations(db, me)
    hidden = {s.row.id: s.hidden_until for s in readable}
    return [
        (reminder, row)
        for reminder, row in db.execute(
            select(Reminder, Message)
            .join(Message, Message.id == Reminder.message_id)
            .where(
                Reminder.user_id == me.id,
                Reminder.state.in_(("waiting", "due")),
                Message.deleted_at.is_(None),
                Message.conversation_id.in_(list(hidden)),
            )
            .order_by(Reminder.remind_at)
        )
        if row.seq > hidden[row.conversation_id]
    ]


def to_look_at(db: Session, me: policy.Person, readable: list[service.Seen] | None = None) -> int:
    """Rappels arrivés et envois qui attendent une décision."""
    return sum(r.state == "due" for r, _ in reminders_of(db, me, readable)) + sum(
        p.state != "waiting" for p in planned_by(db, me.id)
    )


def text_of(box: Cipher, planned: ScheduledMessage) -> str:
    return reveal(box, planned.body, planned.id) or ""
