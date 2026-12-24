"""Confort de la messagerie (#192) : transférer, enregistrer pour plus tard, statut personnalisé.

Menaces : sortir un message d'une conversation privée ou d'un groupe (refusé par
`policies.messaging`) ; faire dire à quelqu'un ce qu'il n'a pas écrit (un message transféré ne se
modifie pas) ; garder par la liste des messages enregistrés un accès perdu (droits relus à chaque
lecture) ; suivre les absences d'un employé (statut écrasé, sans historique, effacé à son terme).
"""

import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import AwareDatetime, BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from jini.files.routes import _store
from jini.http.rate_limit import RateLimit
from jini.identity.sessions import now
from jini.messaging import service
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
    reveal,
    seal_title,
    title_of,
    writable,
)
from jini.messaging.cipher import UnreadableContentError
from jini.messaging.models import Attachment, Message, MessagingPreference, Poll, SavedMessage
from jini.messaging.push import plain
from jini.messaging.routes import (
    PAGE,
    Done,
    Hit,
    MessageOut,
    _excerpt,
    clean_text,
    deliver,
    messages_out,
)
from jini.policies import messaging as policy

router = APIRouter(prefix="/messaging", tags=["messaging"])
# Un transfert recopie des fichiers : bien moins souvent qu'un simple envoi.
forward_limit = RateLimit(maximum=30, window_seconds=60)
LONGEST_STATUS = timedelta(days=366)


class ForwardIn(BaseModel):
    conversation_id: uuid.UUID


class SaveIn(BaseModel):
    saved: bool


class SavedOut(BaseModel):
    messages: list[Hit]


class StatusIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    until: AwareDatetime


@router.post(
    "/messages/{message_id}/forward",
    response_model=MessageOut,
    status_code=201,
    dependencies=[per_person(forward_limit)],
)
def forward(
    request: Request,
    message_id: uuid.UUID,
    data: ForwardIn,
    session: Writer,
    db: DB,
    background: BackgroundTasks,
) -> MessageOut:
    """Une copie, avec le nom de l'auteur d'origine : elle ne dépend plus du premier message.
    Les personnes citées dans le texte ne sont pas prévenues une seconde fois."""
    at = now(request)
    box = cipher(request)
    me = service.person(db, session.user_id, at)
    source, origin = message(db, me, message_id)
    target = conversation(db, me, data.conversation_id)
    check(policy.may_forward(origin.rule, same=origin.row.id == target.row.id))
    target = writable(db, me, target, at)
    if source.deleted_at is not None:
        raise refused(409, "message_deleted", "Ce message est supprimé.")
    if db.get(Poll, source.id) is not None:
        raise refused(409, "poll_not_forwarded", "Un sondage reste dans sa conversation.")
    body = body_of(box, source)
    if body is None:
        raise refused(409, "message_unreadable", "Ce message n'est pas lisible.")
    title = title_of(box, source)
    if not target.rule.is_channel:
        # Pas de sujet dans un groupe : le titre devient la première ligne.
        title, body = None, "\n".join(part for part in (title, body) if part)
    identifier = uuid.uuid4()
    row = Message(
        id=identifier,
        conversation_id=target.row.id,
        author_id=me.id,
        kind=source.kind,
        body=box.encrypt(body.encode(), identifier),
        title=seal_title(box, title, identifier),
        card_kind=source.card_kind,
        card_id=source.card_id,
        forwarded_from=source.forwarded_from or source.id,
        created_at=at,
    )
    db.add(row)
    db.flush()
    store = _store(request)
    for file in db.scalars(
        select(Attachment)
        .where(Attachment.message_id == source.id, Attachment.file_key.is_not(None))
        .order_by(Attachment.uploaded_at, Attachment.id)
    ).all():
        copy = uuid.uuid4()
        try:
            content = box.decrypt_file(store.get(file.storage_key), file.file_key or b"", file.id)
        except UnreadableContentError as exc:
            raise refused(409, "file_integrity_error", "Fichier indisponible.") from exc
        sealed, file_key = box.encrypt_file(content, copy)
        key = f"messages/{at:%Y/%m}/{uuid.uuid4()}"
        store.put(key, sealed, "application/octet-stream")
        name = reveal(box, file.name, file.id) or "fichier"
        db.add(
            Attachment(
                id=copy,
                message_id=row.id,
                storage_key=key,
                file_key=file_key,
                name=box.encrypt(name.encode(), copy),
                kind=file.kind,
                size_bytes=file.size_bytes,
                uploaded_by=me.id,
                uploaded_at=at,
            )
        )
    deliver(request, db, target, row, body, background, at)
    return messages_out(request, db, session, [row], target.hidden_until)[0]


@router.post("/messages/{message_id}/save", response_model=Done)
def save(request: Request, message_id: uuid.UUID, data: SaveIn, session: Writer, db: DB) -> Done:
    """Pour soi seul : ni l'auteur ni les autres ne le savent."""
    at = now(request)
    row, _ = message(db, service.person(db, session.user_id, at), message_id)
    if row.deleted_at is not None:
        raise refused(409, "message_deleted", "Ce message est supprimé.")
    values = {"active": data.saved, "saved_at": at}
    db.execute(
        insert(SavedMessage)
        .values(user_id=session.user_id, message_id=row.id, **values)
        .on_conflict_do_update(
            index_elements=[SavedMessage.user_id, SavedMessage.message_id], set_=values
        )
    )
    return Done()


@router.get("/saved", response_model=SavedOut)
def saved(request: Request, session: Reader, db: DB) -> SavedOut:
    me = service.person(db, session.user_id, now(request))
    box = cipher(request)
    hidden = {s.row.id: s.hidden_until for s in service.visible_conversations(db, me)}
    known = names(db)
    rows = db.scalars(
        select(Message)
        .join(SavedMessage, SavedMessage.message_id == Message.id)
        .where(
            SavedMessage.user_id == me.id,
            SavedMessage.active,
            Message.deleted_at.is_(None),
            Message.conversation_id.in_(list(hidden)),
        )
        .order_by(SavedMessage.saved_at.desc())
    ).all()
    kept = [m for m in rows if m.seq > hidden[m.conversation_id]][: 4 * PAGE]
    return SavedOut(
        messages=[
            Hit(
                conversation_id=m.conversation_id,
                message_id=m.id,
                thread_id=m.thread_id,
                author_id=m.author_id,
                title=title_of(box, m),
                excerpt=_excerpt(plain(body_of(box, m) or "", known))
                or ("Élément de Jini" if m.card_kind else "Fichier joint"),
                at=m.created_at,
            )
            for m in kept
        ]
    )


@router.post("/status", response_model=Done)
def set_status(request: Request, data: StatusIn, session: Writer, db: DB) -> Done:
    at = now(request)
    shown = " ".join(clean_text(data.text).split())
    if not shown:
        raise refused(422, "status_empty", "Écrivez votre statut.")
    if not at < data.until <= at + LONGEST_STATUS:
        raise refused(422, "status_until", "Choisissez une fin à venir, dans l'année.")
    sealed = cipher(request).encrypt(shown.encode(), session.user_id)
    _write_status(db, session.user_id, status=sealed, status_until=data.until)
    return Done()


@router.post("/status/clear", response_model=Done)
def clear_status(session: Writer, db: DB) -> Done:
    _write_status(db, session.user_id, status=None, status_until=None)
    return Done()


def _write_status(db: DB, user_id: uuid.UUID, **values: object) -> None:
    db.execute(
        insert(MessagingPreference)
        .values(user_id=user_id, **values)
        .on_conflict_do_update(index_elements=[MessagingPreference.user_id], set_=values)
    )
