"""Sondage rapide dans une conversation (SPEC §6.L, #193). Il ne vaut ni vote, ni décision, ni
consultation (§6.K) : aucun lien avec `decisions/`.

La question est le texte du message : chiffrée, cherchée, signalée et effacée comme lui. Les choix
sont chiffrés à part. Les réponses ne sont pas anonymes : chaque participant les voit. Seules
comptent celles des personnes qui lisent encore la conversation (étape F4).
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.messaging import service
from jini.messaging.access import reveal
from jini.messaging.cipher import Cipher
from jini.messaging.models import Message, Poll, PollOption, PollVote


class PollOptionOut(BaseModel):
    id: uuid.UUID
    label: str
    people: list[uuid.UUID]


class PollOut(BaseModel):
    options: list[PollOptionOut]
    # Personnes qui lisent la conversation : « 4 personnes ont voté sur 9 ».
    readers: int
    closed_at: datetime | None


def polls_of(
    db: Session, box: Cipher, messages: Sequence[uuid.UUID], at: datetime
) -> dict[uuid.UUID, PollOut]:
    rows = db.execute(
        select(Poll.message_id, Poll.closed_at, Message.conversation_id)
        .join(Message, Message.id == Poll.message_id)
        .where(Poll.message_id.in_(messages))
    ).all()
    if not rows:
        return {}
    readers = {c: service.readers(db, c, at) for c in {r.conversation_id for r in rows}}
    within = {r.message_id: readers[r.conversation_id] for r in rows}
    found = {
        r.message_id: PollOut(options=[], readers=len(within[r.message_id]), closed_at=r.closed_at)
        for r in rows
    }
    people: dict[uuid.UUID, list[uuid.UUID]] = {}
    for vote in db.scalars(
        select(PollVote).where(PollVote.message_id.in_(found)).order_by(PollVote.voted_at)
    ):
        if vote.option_id is not None and vote.user_id in within[vote.message_id]:
            people.setdefault(vote.option_id, []).append(vote.user_id)
    for option in db.scalars(
        select(PollOption).where(PollOption.message_id.in_(found)).order_by(PollOption.position)
    ):
        found[option.message_id].options.append(
            PollOptionOut(
                id=option.id,
                label=reveal(box, option.label, option.id) or "Choix effacé",
                people=people.get(option.id, []),
            )
        )
    return found
