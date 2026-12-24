"""Prévoir un envoi, le changer, l'annuler ; se faire rappeler un message (#195).

Menaces : prévoir dans une conversation dont on n'est pas participant (404) ; lire, changer ou
annuler l'envoi d'autrui (404, la même réponse que pour un envoi inconnu) ; changer un texte
pendant qu'il part (verrou sur la ligne) ; garder un droit perdu depuis (relu par le worker) ;
poser un rappel sur un message qu'on ne voit pas (404) ; remplir la file (limite par personne).
"""

import uuid
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from jini.identity.sessions import now
from jini.messaging import later, push, service
from jini.messaging.access import (
    DB,
    Reader,
    Writer,
    body_of,
    check,
    cipher,
    conversation,
    message,
    names,
    per_person,
    refused,
    title_of,
    writable,
)
from jini.messaging.models import Reminder, ScheduledMessage
from jini.messaging.routes import (
    MAX_BODY,
    Done,
    Hit,
    Priority,
    _excerpt,
    _root,
    clean_text,
    send_limit,
)
from jini.policies import messaging as policy

router = APIRouter(prefix="/messaging", tags=["messaging"])

MAX_WAITING = 50


class ScheduleIn(BaseModel):
    body: str = Field(min_length=1, max_length=MAX_BODY)
    priority: Priority = "normal"
    thread_id: uuid.UUID | None = None
    send_at: AwareDatetime


class RescheduleIn(BaseModel):
    body: str = Field(min_length=1, max_length=MAX_BODY)
    send_at: AwareDatetime


class RemindIn(BaseModel):
    # Vide : plus de rappel.
    remind_at: AwareDatetime | None


class ScheduledOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    thread_id: uuid.UUID | None
    body: str
    priority: Priority
    send_at: datetime
    state: Literal["waiting", "late", "refused"]


class ReminderOut(BaseModel):
    remind_at: datetime
    due: bool
    message: Hit


class LaterOut(BaseModel):
    scheduled: list[ScheduledOut]
    reminders: list[ReminderOut]


def _moment(wanted: datetime, at: datetime) -> None:
    # « Maintenant » est accepté : le worker envoie à la minute suivante.
    if not at - timedelta(minutes=1) <= wanted <= at + policy.LONGEST_WAIT:
        raise refused(422, "moment_refused", "Choisissez une heure à venir, dans l'année.")


def _text(body: str) -> str:
    text = clean_text(body)
    if not text:
        raise refused(422, "message_empty", "Écrivez un message.")
    return text


def _out(request: Request, row: ScheduledMessage) -> ScheduledOut:
    return ScheduledOut(
        id=row.id,
        conversation_id=row.conversation_id,
        thread_id=row.thread_id,
        body=later.text_of(cipher(request), row),
        priority=row.priority,  # type: ignore[arg-type]
        send_at=row.send_at,
        state=row.state,  # type: ignore[arg-type]
    )


def _own(db: DB, me: uuid.UUID, identifier: uuid.UUID) -> ScheduledMessage:
    row = db.get(ScheduledMessage, identifier, with_for_update=True, populate_existing=True)
    if row is None or row.author_id != me:
        raise refused(404, "scheduled_not_found", "Envoi introuvable.")
    if row.state in ("sent", "cancelled"):
        raise refused(409, "scheduled_settled", "Ce message est déjà parti ou annulé.")
    return row


@router.post(
    "/conversations/{conversation_id}/scheduled",
    response_model=ScheduledOut,
    status_code=201,
    dependencies=[per_person(send_limit)],
)
def schedule(
    request: Request, conversation_id: uuid.UUID, data: ScheduleIn, session: Writer, db: DB
) -> ScheduledOut:
    at = now(request)
    box = cipher(request)
    me = service.person(db, session.user_id, at)
    seen = conversation(db, me, conversation_id)
    seen = writable(db, me, seen, at)
    body = _text(data.body)
    check(service.may_call(me, seen, body))
    _moment(data.send_at, at)
    root = _root(db, me, seen, data.thread_id) if data.thread_id else None
    # Un seul compte à la fois par personne : deux envois simultanés ne dépassent pas la limite.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"scheduled:{me.id}"))))
    if len(later.planned_by(db, me.id)) >= MAX_WAITING:
        raise refused(409, "scheduled_full", f"{MAX_WAITING} envois prévus au plus à la fois.")
    identifier = uuid.uuid4()
    row = ScheduledMessage(
        id=identifier,
        conversation_id=seen.row.id,
        author_id=me.id,
        thread_id=root.id if root else None,
        body=box.encrypt(body.encode(), identifier),
        priority=data.priority,
        send_at=data.send_at,
        created_at=at,
        state="waiting",
    )
    db.add(row)
    db.flush()
    return _out(request, row)


@router.get("/later", response_model=LaterOut)
def upcoming(request: Request, session: Reader, db: DB) -> LaterOut:
    """Pour soi seul : ni les participants ni la direction ne voient un envoi prévu."""
    me = service.person(db, session.user_id, now(request))
    box, known = cipher(request), names(db)
    return LaterOut(
        scheduled=[_out(request, row) for row in later.planned_by(db, me.id)],
        reminders=[
            ReminderOut(
                remind_at=reminder.remind_at,
                due=reminder.state == "due",
                message=Hit(
                    conversation_id=m.conversation_id,
                    message_id=m.id,
                    thread_id=m.thread_id,
                    author_id=m.author_id,
                    title=title_of(box, m),
                    excerpt=_excerpt(push.plain(body_of(box, m) or "", known))
                    or ("Élément de Jini" if m.card_kind else "Fichier joint"),
                    at=m.created_at,
                ),
            )
            for reminder, m in later.reminders_of(db, me)
        ],
    )


@router.post("/scheduled/{scheduled_id}/edit", response_model=ScheduledOut)
def reschedule(
    request: Request, scheduled_id: uuid.UUID, data: RescheduleIn, session: Writer, db: DB
) -> ScheduledOut:
    at = now(request)
    me = service.person(db, session.user_id, at)
    row = _own(db, me.id, scheduled_id)
    writable(db, me, conversation(db, me, row.conversation_id), at)
    body = _text(data.body)
    _moment(data.send_at, at)
    row.body = cipher(request).encrypt(body.encode(), row.id)
    row.send_at = data.send_at
    row.state, row.settled_at = "waiting", None
    db.flush()
    return _out(request, row)


@router.post("/scheduled/{scheduled_id}/cancel", response_model=Done)
def cancel(request: Request, scheduled_id: uuid.UUID, session: Writer, db: DB) -> Done:
    """Le texte est effacé tout de suite : il n'est jamais parti."""
    row = _own(db, session.user_id, scheduled_id)
    row.state, row.body, row.settled_at = "cancelled", None, now(request)
    return Done()


@router.post("/messages/{message_id}/remind", response_model=Done)
def remind(
    request: Request, message_id: uuid.UUID, data: RemindIn, session: Writer, db: DB
) -> Done:
    at = now(request)
    if data.remind_at is None:
        # Toujours possible, même quand le message n'est plus visible.
        reminder = db.get(Reminder, (session.user_id, message_id), with_for_update=True)
        if reminder is not None:
            reminder.state = "done"
        return Done()
    row, _ = message(db, service.person(db, session.user_id, at), message_id)
    if row.deleted_at is not None:
        raise refused(409, "message_deleted", "Ce message est supprimé.")
    _moment(data.remind_at, at)
    values = {"remind_at": data.remind_at, "state": "waiting"}
    db.execute(
        insert(Reminder)
        .values(user_id=session.user_id, message_id=row.id, **values)
        .on_conflict_do_update(index_elements=[Reminder.user_id, Reminder.message_id], set_=values)
    )
    return Done()
