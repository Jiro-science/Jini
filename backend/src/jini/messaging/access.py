"""Ce que les routes de la messagerie partagent : session, droits, clés et refus."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.db.session import db_session, engine_for
from jini.http.rate_limit import RateLimit
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, current_session
from jini.messaging import ownership, service
from jini.messaging.cipher import Cipher, UnreadableContentError
from jini.messaging.models import Message
from jini.messaging.realtime import Hub
from jini.organisation.models import PersonProfile
from jini.policies import messaging as policy
from jini.policies.common import PolicyDecision

DB = Annotated[Session, Depends(db_session, scope="function")]
Reader = Annotated[CurrentSession, requires(Permission.MESSAGING_USE)]
Writer = Annotated[CurrentSession, requires(Permission.MESSAGING_USE, csrf=True)]

FORMER = "Ancien compte"
# Par personne, toute action annoncée aux autres : chacune leur fait relire la messagerie. Comptée
# avant toute écriture, fichiers compris.
act_limit = RateLimit(maximum=120, window_seconds=60)


def per_person(limit: RateLimit) -> Any:
    """Limite comptée par personne, une fois la session lue : tout un bureau partage la même
    adresse, et une demande renvoyée parce que le serveur était chargé ne compte pas deux fois."""

    async def count(session: Annotated[CurrentSession, Depends(current_session)]) -> None:
        limit.hit(str(session.user_id))

    return Depends(count)


def refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def check(decision: PolicyDecision) -> None:
    if not decision.allowed:
        raise refused(403, "messaging_refused", f"{decision.reason}.")


def cipher(request: Request) -> Cipher:
    state = request.app.state
    found: Cipher | None = getattr(state, "message_cipher", None)
    if found is None:
        keys = state.settings.message_keys
        if keys is None:
            raise refused(503, "messaging_unavailable", "La messagerie n'est pas configurée.")
        found = state.message_cipher = Cipher(keys.get_secret_value())
    return found


def hub(request: Request) -> Hub:
    state = request.app.state
    found: Hub | None = getattr(state, "messaging_hub", None)
    if found is None:
        found = state.messaging_hub = Hub(engine_for(state.settings, state), state.clock)
    return found


def body_of(box: Cipher, row: Message) -> str | None:
    """Texte en clair ; None s'il est supprimé, effacé ou illisible."""
    if row.body is None or row.deleted_at is not None:
        return None
    return reveal(box, row.body, row.id)


def _title_key(message_id: uuid.UUID) -> uuid.UUID:
    """Le titre est lié à son message, et ne se déchiffre pas à la place du texte."""
    return uuid.uuid5(message_id, "title")


def seal_title(box: Cipher, title: str | None, message_id: uuid.UUID) -> bytes | None:
    return box.encrypt(title.encode(), _title_key(message_id)) if title else None


def reveal_title(box: Cipher, stored: bytes | None, message_id: uuid.UUID) -> str | None:
    return reveal(box, stored, _title_key(message_id))


def title_of(box: Cipher, row: Message) -> str | None:
    """Titre d'un sujet ; None sans titre, ou si le message est supprimé."""
    return None if row.deleted_at is not None else reveal_title(box, row.title, row.id)


def headed(title: str | None, text: str) -> str:
    """Un message en une phrase : « titre : texte »."""
    return " : ".join(part for part in (title, text) if part)


def one_line(text: str) -> str:
    """Sur une ligne ; une espace insécable le reste (« Titre : texte »)."""
    return re.sub(r"[^\S\u00a0\u202f]+", " ", text).strip()


def reveal(box: Cipher, stored: bytes | None, bound_to: uuid.UUID) -> str | None:
    if stored is None:
        return None
    try:
        return box.decrypt(stored, bound_to).decode()
    except UnreadableContentError:
        return None


def names(db: Session) -> dict[uuid.UUID, str]:
    return {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
        )
    }


def conversation(db: Session, me: policy.Person, conversation_id: uuid.UUID) -> service.Seen:
    """404 pour une conversation inconnue ou d'autrui : la même réponse."""
    seen = service.conversation_for(db, me, conversation_id)
    if seen is None:
        raise refused(404, "conversation_not_found", "Conversation introuvable.")
    return seen


def message(
    db: Session, me: policy.Person, message_id: uuid.UUID, *, lock: bool = False
) -> tuple[Message, service.Seen]:
    found = service.message_for(db, me, message_id, lock=lock)
    if found is None:
        raise refused(404, "message_not_found", "Message introuvable.")
    return found


def locked_message(
    db: Session, me: policy.Person, message_id: uuid.UUID, at: datetime
) -> tuple[Message, service.Seen]:
    """Avant de changer un message : le verrou de la conversation d'abord, le sien ensuite, dans le
    même ordre qu'un envoi. À l'envers, une correction et une réponse se bloquent l'une l'autre."""
    _, seen = message(db, me, message_id)
    ownership.before_writing(db, seen.row.id, at)
    return message(db, me, message_id, lock=True)


def settled(db: Session, me: policy.Person, conversation_id: uuid.UUID) -> service.Seen:
    """Avant de changer les participants : seul sur la conversation, et droits relus ensuite.
    Une demande partie avant un retrait ne passe pas après lui avec un droit périmé."""
    act_limit.hit(str(me.id))
    conversation(db, me, conversation_id)
    service.hold(db, conversation_id, alone=True)
    return conversation(db, me, conversation_id)


def writable(db: Session, me: policy.Person, seen: service.Seen, at: datetime) -> service.Seen:
    """Peut-elle écrire ici ? Répond après les arrivées et les départs en cours. L'instant d'une
    écriture se prend ensuite : l'attente a pu durer."""
    act_limit.hit(str(me.id))
    ownership.before_writing(db, seen.row.id, at)
    seen = conversation(db, me, seen.row.id)
    check(service.may_write(db, me, seen, at))
    return seen
