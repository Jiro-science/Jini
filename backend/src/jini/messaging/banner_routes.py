"""Bandeaux (SPEC §6.L, RG-55, ADR-0060, #242) : une information générale, en haut d'une
conversation. Un bandeau est un message épinglé mis en avant, pas un second système.

Menaces : prévenir toute une équipe sans en être propriétaire (`policies.may_banner`, revérifié
sous le verrou) ; en apprendre l'existence sans lire la conversation (404 de `conversation`) ;
deux bandeaux publiés au même instant (seul sur la conversation, et un index unique en base) ;
harceler de notifications (même limite par personne que les messages).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy import update

from jini.identity.sessions import now
from jini.messaging import delivery, service
from jini.messaging.access import (
    DB,
    Writer,
    check,
    cipher,
    locked_message,
    per_person,
    refused,
    settled,
    writable,
)
from jini.messaging.models import Message
from jini.messaging.routes import (
    BANNER_TOO_LONG,
    MAX_BODY,
    Done,
    MessageOut,
    clean_text,
    deliver,
    messages_out,
    send_limit,
)
from jini.policies import messaging as policy

router = APIRouter(prefix="/messaging", tags=["messaging"])


class BannerIn(BaseModel):
    body: Annotated[str, StringConstraints(max_length=MAX_BODY)]


@router.post(
    "/conversations/{conversation_id}/banner",
    response_model=MessageOut,
    status_code=201,
    dependencies=[per_person(send_limit)],
)
def publish(
    request: Request,
    conversation_id: uuid.UUID,
    data: BannerIn,
    session: Writer,
    db: DB,
    background: BackgroundTasks,
) -> MessageOut:
    """Remplace le bandeau en cours, qui reste dans la discussion et dans « Épinglés »."""
    me = service.person(db, session.user_id, now(request))
    # Seul sur la conversation : deux bandeaux ne se croisent pas.
    at = now(request)
    seen = writable(db, me, settled(db, me, conversation_id), at)
    check(policy.may_banner(me, seen.rule))
    body = clean_text(data.body)
    if not body:
        raise refused(422, "message_empty", "Écrivez le bandeau.")
    if len(body) > policy.BANNER_LENGTH:
        raise refused(422, "banner_too_long", BANNER_TOO_LONG)
    db.execute(
        update(Message)
        .where(Message.conversation_id == seen.row.id, Message.banner == "shown")
        .values(banner="past")
    )
    identifier = uuid.uuid4()
    row = Message(
        id=identifier,
        conversation_id=seen.row.id,
        author_id=me.id,
        kind="text",
        body=cipher(request).encrypt(body.encode(), identifier),
        pinned_at=at,
        pinned_by=me.id,
        banner="shown",
        created_at=at,
    )
    db.add(row)
    db.flush()
    delivery.mention(db, seen, row, body, at, everyone=True)
    deliver(request, db, seen, row, body, background, at)
    return messages_out(request, db, session, [row], seen.hidden_until)[0]


@router.post("/messages/{message_id}/banner/remove", response_model=Done)
def remove(request: Request, message_id: uuid.UUID, session: Writer, db: DB) -> Done:
    """Le retire du haut ; il reste dans la discussion et dans « Épinglés »."""
    at = now(request)
    me = service.person(db, session.user_id, at)
    row, seen = locked_message(db, me, message_id, at)
    check(policy.may_remove_banner(me, seen.rule, author=row.author_id))
    seen = writable(db, me, seen, at)
    if row.banner == "shown":
        row.banner = "past"
        service.announce(db, "changed", seen.row.id, by=me.id, message=str(row.id))
    return Done()
