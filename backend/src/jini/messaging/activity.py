"""Fil d'activité (SPEC §6.L, ADR-0054, #210) : ce qui s'est passé pour moi dans la messagerie,
sur 30 jours.

Rien n'est enregistré, sauf le repère « lu jusqu'à » : le fil se **déduit** des mentions, réponses,
réactions, arrivées et messages mis en avant.

Menaces : garder dans le fil ce qu'on ne lit plus (il part des conversations visibles maintenant et
de leur historique caché, à chaque lecture ; un message supprimé en sort) ; y apprendre l'existence
d'un canal privé (même point de départ) ; suivre l'activité de quelqu'un d'autre (seulement le sien,
et jamais la présence).
"""

import uuid
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import AwareDatetime, BaseModel
from sqlalchemy import ColumnElement, and_, func, literal, or_, select, union_all
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from jini.http.rate_limit import RateLimit
from jini.identity.sessions import now
from jini.messaging import service, threads
from jini.messaging.access import DB, Reader, Writer, body_of, cipher, names, title_of
from jini.messaging.models import (
    Conversation,
    ConversationState,
    Mention,
    Message,
    MessagingPreference,
    Participant,
    Reaction,
    TeamMember,
)
from jini.messaging.push import plain
from jini.policies import messaging as policy

router = APIRouter(prefix="/messaging", tags=["messaging"])
activity_limit = RateLimit(maximum=120, window_seconds=60)
# Éléments rendus, les plus récents d'abord.
SHOWN = 200

Kind = Literal["mention", "everyone", "reply", "banner", "reaction", "added", "important", "pinned"]


class ActivityItem(BaseModel):
    kind: Kind
    at: datetime
    by: uuid.UUID
    conversation_id: uuid.UUID
    message_id: uuid.UUID | None = None
    # Début du message ; vide pour une arrivée.
    excerpt: str | None = None
    # Titre d'un ancien sujet.
    title: str | None = None
    reaction: str | None = None
    # Arrivée : dans l'équipe, ou dans un groupe avec l'historique d'une conversation à deux.
    team_id: uuid.UUID | None = None
    shared_history: bool = False
    unread: bool


class ActivityOut(BaseModel):
    items: list[ActivityItem]


class ReadIn(BaseModel):
    until: AwareDatetime


class Done(BaseModel):
    done: bool = True


# Un message n'apparaît qu'une fois, pour sa raison la plus directe.
ORDER: tuple[Kind, ...] = ("mention", "reply", "banner", "everyone", "important", "pinned")


def items(
    db: Session, me: policy.Person, at: datetime, readable: list[service.Seen] | None = None
) -> list[tuple[ActivityItem, Message | None]]:
    """Le fil, sans les extraits. Tout part des conversations lisibles maintenant (`readable`, si
    la page vient de les lire)."""
    if readable is None:
        readable = service.visible_conversations(db, me)
    since = at - policy.ACTIVITY_KEPT
    preference = db.get(MessagingPreference, me.id, populate_existing=True)
    read_at = preference.activity_read_at if preference else None
    seen = {s.row.id: s for s in readable}
    states = {
        s.conversation_id: s
        for s in db.scalars(select(ConversationState).where(ConversationState.user_id == me.id))
    }
    # Canal masqué : seulement ce qui s'adresse à la personne.
    quiet = {cid for cid, state in states.items() if state.hidden}

    def unread(moment: datetime) -> bool:
        return read_at is None or moment > read_at

    def shown(row: Message) -> bool:
        return row.seq > seen[row.conversation_id].hidden_until

    ids = list(seen)
    alive = and_(Message.conversation_id.in_(ids), Message.deleted_at.is_(None))
    recent = and_(alive, Message.created_at > since, Message.author_id != me.id)
    cited, root = aliased(Message), aliased(Message)
    mine = and_(Mention.message_id == Message.id, Mention.user_id == me.id)
    reasons: dict[Kind, ColumnElement[bool]] = {
        "mention": select(Mention.message_id).where(mine, ~Mention.everyone).exists(),
        "everyone": select(Mention.message_id).where(mine, Mention.everyone).exists(),
        "reply": or_(
            select(cited.id).where(cited.id == Message.reply_to, cited.author_id == me.id).exists(),
            select(root.id)
            .where(root.id == Message.thread_id, threads.followed_by(me.id, root))
            .exists(),
        ),
        "banner": Message.banner.is_not(None),
        "important": Message.priority != "normal",
    }
    found: list[tuple[ActivityItem, Message | None]] = []
    taken: set[uuid.UUID] = set()

    def add(kind: Kind, row: Message, moment: datetime, by: uuid.UUID, **more: str) -> None:
        found.append(
            (
                ActivityItem(
                    kind=kind,
                    at=moment,
                    by=by,
                    conversation_id=row.conversation_id,
                    message_id=row.id,
                    unread=unread(moment),
                    **more,  # type: ignore[arg-type]
                ),
                row,
            )
        )

    def latest(where: ColumnElement[bool]) -> Iterable[Message]:
        return db.scalars(select(Message).where(where).order_by(Message.seq.desc()).limit(SHOWN))

    # Les derniers de chaque raison, en deux requêtes au lieu d'une par raison.
    newest = union_all(
        *(
            select(
                select(Message.id, Message.seq, literal(kind).label("kind"))
                .where(recent, reasons[kind])
                .order_by(Message.seq.desc())
                .limit(SHOWN)
                .subquery()
            )
            for kind in ORDER[:-1]
        )
    )
    picked: dict[str, list[tuple[int, uuid.UUID]]] = {}
    for message_id, seq, reason in db.execute(newest):
        picked.setdefault(reason, []).append((seq, message_id))
    wanted = {message_id for chosen in picked.values() for _, message_id in chosen}
    rows = {m.id: m for m in db.scalars(select(Message).where(Message.id.in_(wanted)))}
    for kind in ORDER[:-1]:
        for _, message_id in sorted(picked.get(kind, ()), reverse=True):
            row = rows[message_id]
            loud = kind in ("mention", "reply") or row.conversation_id not in quiet
            if row.id not in taken and shown(row) and loud:
                taken.add(row.id)
                add(kind, row, row.created_at, row.author_id)
    # Un bandeau est déjà dans le fil, sous ce nom.
    pinned = and_(
        alive, Message.pinned_at > since, Message.pinned_by != me.id, Message.banner.is_(None)
    )
    for row in latest(pinned):
        if shown(row) and row.conversation_id not in quiet and row.pinned_at and row.pinned_by:
            add("pinned", row, row.pinned_at, row.pinned_by)

    for reaction, row in db.execute(
        select(Reaction, Message)
        .join(Message, Message.id == Reaction.message_id)
        .where(
            alive,
            Message.author_id == me.id,
            Reaction.active,
            Reaction.user_id != me.id,
            Reaction.reacted_at > since,
        )
        .order_by(Reaction.reacted_at.desc())
        .limit(SHOWN)
    ):
        if shown(row):
            add(
                "reaction",
                row,
                reaction.reacted_at or at,
                reaction.user_id,
                reaction=reaction.reaction,
            )

    # Lu dans sa conversation, ou autrefois dans son fil : lu ici aussi.
    in_threads = {row.thread_id for _, row in found if row is not None and row.thread_id}
    read_there = threads.read_until(db, me.id, in_threads)
    for item, message in found:
        if message is None or item.kind in ("reaction", "pinned"):
            continue
        state = states.get(message.conversation_id)
        there = state.read_until if state else 0
        if message.thread_id:
            there = max(there, read_there.get(message.thread_id, 0))
        if message.seq <= there:
            item.unread = False

    found += [(item, None) for item in _arrivals(db, me, seen, since, unread)]
    found.sort(key=lambda pair: pair[0].at, reverse=True)
    return found[:SHOWN]


def _arrivals(
    db: Session,
    me: policy.Person,
    seen: Mapping[uuid.UUID, service.Seen],
    since: datetime,
    unread: Callable[[datetime], bool],
) -> list[ActivityItem]:
    """Groupes, canaux privés et équipes communes où quelqu'un l'a ajoutée."""
    arrivals = []
    for passage in db.scalars(
        select(Participant).where(
            Participant.user_id == me.id,
            Participant.added_by != me.id,
            Participant.left_at.is_(None),
            Participant.joined_at > since,
        )
    ):
        there = seen.get(passage.conversation_id)
        if there is None or there.row.kind == "direct":
            continue
        source = db.get(Conversation, there.row.shared_from) if there.row.shared_from else None
        arrivals.append(
            ActivityItem(
                kind="added",
                at=passage.joined_at,
                by=passage.added_by,
                conversation_id=passage.conversation_id,
                # Son accord n'est pas demandé pour ce partage : elle en est au moins prévenue.
                shared_history=source is not None
                and str(me.id) in (source.direct_key or "").split(":"),
                unread=unread(passage.joined_at),
            )
        )
    general = {s.row.team_id: s.row.id for s in seen.values() if s.row.general}
    for member in db.scalars(
        select(TeamMember).where(
            TeamMember.user_id == me.id,
            TeamMember.added_by != me.id,
            TeamMember.removed_at.is_(None),
            TeamMember.added_at > since,
        )
    ):
        if member.team_id in general:
            arrivals.append(
                ActivityItem(
                    kind="added",
                    at=member.added_at,
                    by=member.added_by,
                    conversation_id=general[member.team_id],
                    team_id=member.team_id,
                    unread=unread(member.added_at),
                )
            )
    return arrivals


def count(
    db: Session, me: policy.Person, at: datetime, readable: list[service.Seen] | None = None
) -> int:
    return sum(1 for item, _ in items(db, me, at, readable) if item.unread)


@router.get("/activity", response_model=ActivityOut)
def activity(request: Request, session: Reader, db: DB) -> ActivityOut:
    activity_limit.hit(str(session.user_id))
    at = now(request)
    box, known = cipher(request), names(db)
    me = service.person(db, session.user_id, at)
    found = []
    listed = items(db, me, at)
    for item, row in listed:
        if row is not None:
            item.title = title_of(box, row)
            text = plain(body_of(box, row) or "", known)
            item.excerpt = text or ("Élément de Jini" if row.card_kind else "Fichier joint")
        found.append(item)
    return ActivityOut(items=found)


@router.post("/activity/read", response_model=Done)
def read_activity(request: Request, data: ReadIn, session: Writer, db: DB) -> Done:
    """Tout ce qui date d'avant `until` est lu ; le repère ne recule pas."""
    at = now(request)
    # Borné des deux côtés : une date de l'an 1 s'enregistre, mais ne se relit plus.
    until = max(min(data.until, at), at - policy.ACTIVITY_KEPT)
    statement = insert(MessagingPreference).values(user_id=session.user_id, activity_read_at=until)
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[MessagingPreference.user_id],
            set_={
                "activity_read_at": func.greatest(
                    MessagingPreference.activity_read_at, statement.excluded.activity_read_at
                )
            },
        )
    )
    return Done()
