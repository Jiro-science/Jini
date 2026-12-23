"""Sondage rapide dans une conversation (SPEC §6.L, #193). Il ne vaut ni vote, ni décision, ni
consultation (§6.K) : aucun lien avec `decisions/`.

La question est le texte du message : chiffrée, cherchée, signalée et effacée comme lui. Les choix
sont chiffrés à part. Les réponses ne sont pas anonymes : chaque participant les voit.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.messaging.access import reveal
from jini.messaging.cipher import Cipher
from jini.messaging.models import Poll, PollOption, PollVote


class PollOptionOut(BaseModel):
    id: uuid.UUID
    label: str
    people: list[uuid.UUID]


class PollOut(BaseModel):
    options: list[PollOptionOut]
    closed_at: datetime | None


def polls_of(db: Session, box: Cipher, messages: Sequence[uuid.UUID]) -> dict[uuid.UUID, PollOut]:
    found = {
        p.message_id: PollOut(options=[], closed_at=p.closed_at)
        for p in db.scalars(select(Poll).where(Poll.message_id.in_(messages)))
    }
    if not found:
        return {}
    people: dict[uuid.UUID, list[uuid.UUID]] = {}
    for vote in db.scalars(
        select(PollVote).where(PollVote.message_id.in_(found)).order_by(PollVote.voted_at)
    ):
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
