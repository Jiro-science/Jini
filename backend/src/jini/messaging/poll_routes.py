"""Créer un sondage, répondre, le clore (#193).

Menaces : répondre sans être participant (404) ; voter deux fois par des envois simultanés (une
seule ligne par personne, clé primaire) ; répondre après la clôture, ou changer la question une fois
les réponses données (verrou sur le message, correction refusée) ; répondre à un sondage par le
choix d'un autre (clé étrangère sur le couple).
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from jini.identity.sessions import now
from jini.messaging import service
from jini.messaging.access import (
    DB,
    Writer,
    check,
    cipher,
    conversation,
    locked_message,
    per_person,
    refused,
    writable,
)
from jini.messaging.models import Message, Poll, PollOption, PollVote
from jini.messaging.routes import MessageOut, clean_text, deliver, messages_out, send_limit
from jini.policies import messaging as policy

router = APIRouter(prefix="/messaging", tags=["messaging"])


class PollIn(BaseModel):
    question: str = Field(min_length=1, max_length=300)
    options: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(
        min_length=2, max_length=10
    )


class VoteIn(BaseModel):
    # Vide : la personne retire sa réponse.
    option_id: uuid.UUID | None


@router.post(
    "/conversations/{conversation_id}/polls",
    response_model=MessageOut,
    status_code=201,
    dependencies=[per_person(send_limit)],
)
def create_poll(
    request: Request,
    conversation_id: uuid.UUID,
    data: PollIn,
    session: Writer,
    db: DB,
    background: BackgroundTasks,
) -> MessageOut:
    at = now(request)
    box = cipher(request)
    me = service.person(db, session.user_id, at)
    seen = conversation(db, me, conversation_id)
    seen = writable(db, me, seen, at)
    question = " ".join(clean_text(data.question).split())
    options = [" ".join(clean_text(o).split()) for o in data.options]
    if not question or not all(options):
        raise refused(422, "poll_incomplete", "Écrivez la question et chaque choix.")
    if len({o.casefold() for o in options}) < len(options):
        raise refused(422, "poll_same_options", "Deux choix sont identiques.")
    identifier = uuid.uuid4()
    row = Message(
        id=identifier,
        conversation_id=seen.row.id,
        author_id=me.id,
        kind="text",
        body=box.encrypt(question.encode(), identifier),
        created_at=at,
    )
    db.add(row)
    db.flush()
    db.add(Poll(message_id=row.id))
    db.flush()
    for position, label in enumerate(options):
        option = uuid.uuid4()
        db.add(
            PollOption(
                id=option,
                message_id=row.id,
                position=position,
                label=box.encrypt(label.encode(), option),
            )
        )
    db.flush()
    deliver(request, db, seen, row, f"Sondage : {question}", background, at)
    return messages_out(request, db, session, [row], seen.hidden_until)[0]


def _open_poll(
    db: DB, me: policy.Person, message_id: uuid.UUID, at: datetime
) -> tuple[Message, Poll, service.Seen]:
    """Le message est verrouillé : une réponse et une clôture ne se croisent pas."""
    row, seen = locked_message(db, me, message_id, at)
    poll = db.get(Poll, row.id, populate_existing=True)
    if poll is None or row.deleted_at is not None:
        raise refused(404, "poll_not_found", "Sondage introuvable.")
    if poll.closed_at is not None:
        raise refused(409, "poll_closed", "Ce sondage est clos.")
    return row, poll, seen


@router.post("/messages/{message_id}/vote", response_model=MessageOut)
def vote(
    request: Request, message_id: uuid.UUID, data: VoteIn, session: Writer, db: DB
) -> MessageOut:
    """Une réponse par personne ; la suivante remplace la précédente, un choix vide la retire."""
    at = now(request)
    me = service.person(db, session.user_id, at)
    row, _, seen = _open_poll(db, me, message_id, at)
    seen = writable(db, me, seen, at)
    if data.option_id is not None and not db.scalar(
        select(PollOption.id).where(
            PollOption.id == data.option_id, PollOption.message_id == row.id
        )
    ):
        raise refused(404, "poll_option_not_found", "Choix introuvable.")
    values = {"option_id": data.option_id, "voted_at": at}
    db.execute(
        insert(PollVote)
        .values(message_id=row.id, user_id=me.id, **values)
        .on_conflict_do_update(index_elements=[PollVote.message_id, PollVote.user_id], set_=values)
    )
    service.announce(db, "changed", seen.row.id, by=me.id, message=str(row.id))
    db.flush()
    return messages_out(request, db, session, [row], seen.hidden_until)[0]


@router.post("/messages/{message_id}/close-poll", response_model=MessageOut)
def close_poll(request: Request, message_id: uuid.UUID, session: Writer, db: DB) -> MessageOut:
    at = now(request)
    me = service.person(db, session.user_id, at)
    row, poll, seen = _open_poll(db, me, message_id, at)
    check(policy.may_close_poll(me, author=row.author_id))
    # Une équipe ou un canal fermé est en lecture seule, sondages compris.
    seen = writable(db, me, seen, at)
    poll.closed_at = at
    service.announce(db, "changed", seen.row.id, by=me.id, message=str(row.id))
    db.flush()
    return messages_out(request, db, session, [row], seen.hidden_until)[0]
