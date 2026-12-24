"""Messagerie : routes (SPEC §6.L, ADR-0053, #191).

Menaces : lire une conversation dont on n'est pas participant, par son identifiant, un message,
un fichier, une citation, la recherche ou le temps réel (404 partout, vérifié à chaque requête) ;
garder l'accès après un retrait ou la perte d'une fonction (droits recalculés à chaque requête et
à chaque événement) ; associé extérieur qui écrit à tous (policies.messaging) ; lien ou HTML piégé
(texte brut renvoyé tel quel, mis en forme par l'interface sans HTML) ; texte dans les journaux
(jamais, la recherche passe par le corps d'un POST) ; surveillance (présence sans historique,
« Vu » réciproque).
"""

import asyncio
import time
import unicodedata
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.config import Settings
from jini.db.session import engine_for
from jini.files.routes import _store, clean_name, read_upload, upload_rate_limit
from jini.files.types import MEDIA_TYPES, FileKind, detect
from jini.http.file_response import EventStreamResponse, VerifiedFileResponse
from jini.http.rate_limit import RateLimit
from jini.identity.models import User, UserSession
from jini.identity.permissions import Permission, effective_permissions, roles_of
from jini.identity.roles import Function
from jini.identity.sessions import CurrentSession, now
from jini.messaging import (
    activity,
    cards,
    delivery,
    former,
    later,
    ownership,
    polls,
    push,
    service,
    tabs,
    threads,
    topics,
)
from jini.messaging.access import (
    DB,
    FORMER,
    Reader,
    Writer,
    act_limit,
    body_of,
    check,
    cipher,
    conversation,
    headed,
    hub,
    locked_message,
    message,
    names,
    one_line,
    refused,
    reveal,
    reveal_title,
    seal_title,
    settled,
    title_of,
    writable,
)
from jini.messaging.cipher import Cipher, UnreadableContentError
from jini.messaging.models import (
    Attachment,
    Conversation,
    ConversationState,
    Mention,
    Message,
    MessageVersion,
    MessagingPreference,
    Participant,
    Poll,
    PushSubscription,
    Reaction,
    SavedMessage,
    Team,
)
from jini.messaging.realtime import ALIVE
from jini.messaging.reports import concerned, handles, waiting_reports
from jini.organisation.models import Department, PersonProfile
from jini.organisation.photos import current_photos
from jini.policies import messaging as policy

router = APIRouter(prefix="/messaging", tags=["messaging"])

MAX_BODY = 4000
MAX_FILES = 10
# Réponses montrées sous un message de canal, avant de demander les autres.
REPLIES = 3
PAGE = 50
# Fils suivis montrés dans les détails d'un canal.
FOLLOWED = 20
EXCERPT = 140
MAX_TITLE = 120
# Photos montrées à côté du nombre de réponses.
REPLIERS = 3
# Recherche : messages les plus récents parcourus, et résultats rendus.
SEARCHED, FOUND = 20_000, 50
IMAGES = {FileKind.JPEG, FileKind.PNG}
HEARTBEAT_SECONDS = 20
# Compteurs par adresse : larges, tout un bureau peut partager la même.
send_limit = RateLimit(maximum=300, window_seconds=60)
# Par personne : un bureau partage la même adresse, et chacun garde sa part.
overview_limit = RateLimit(maximum=360, window_seconds=60)
search_limit = RateLimit(maximum=60, window_seconds=60)
typing_limit = RateLimit(maximum=600, window_seconds=60)

MAX_NAME = 80
# Lettres et symboles qui ne s'affichent pas : remplissages du coréen, braille vide.
BLANKS = "\u115f\u1160\u2800\u3164\uffa0"

Priority = Literal["normal", "important", "urgent"]
Notify = Literal["all", "mentions", "none"]


def clean_text(body: str) -> str:
    """Texte brut, sans caractère de contrôle ni d'inversion du sens de lecture."""
    text = unicodedata.normalize("NFC", body.replace("\r\n", "\n"))
    return "".join(
        c for c in text if c == "\n" or c == "\u200d" or unicodedata.category(c) not in ("Cc", "Cf")
    ).strip()


def _one_line(name: str) -> str:
    """Un nom sert de titre de notification : visible, sur une ligne, sans inversion."""
    return _visible(" ".join(clean_text(name).split()), MAX_NAME)


def _visible(line: str, longest: int) -> str:
    # Après le nettoyage, qui peut allonger le texte.
    if len(line) > longest:
        raise ValueError("nom trop long")
    if not any(unicodedata.category(c)[0] in "LNPS" and c not in BLANKS for c in line):
        raise ValueError("nom vide")
    return line


def _topic(title: str) -> str:
    """Titre d'un sujet, sous les mêmes règles qu'un nom ; vide : pas de titre."""
    line = " ".join(clean_text(title).split())
    return _visible(line, MAX_TITLE) if line else ""


Name = Annotated[str, StringConstraints(max_length=MAX_NAME), AfterValidator(_one_line)]
Title = Annotated[str, StringConstraints(max_length=MAX_TITLE), AfterValidator(_topic)]
# Numéro d'un message, dans les bornes de la base.
Seq = Annotated[int, Field(ge=0, le=2**63 - 1)]


# --- Modèles ---


class StatusOut(BaseModel):
    text: str
    until: datetime


class PersonOut(BaseModel):
    id: uuid.UUID
    given_name: str
    family_name: str
    photo: uuid.UUID | None
    # Peut-on lui écrire en privé, et l'ajouter à un groupe ?
    contact: bool
    member: bool
    # Statut personnalisé en cours, pour soi et les personnes à qui l'on peut écrire.
    status: StatusOut | None
    # Fonctions en vigueur, déjà montrées par la carte de profil ; vide pour un ancien compte.
    functions: list[str]


class LastMessage(BaseModel):
    author_id: uuid.UUID
    excerpt: str | None
    has_files: bool
    has_card: bool
    at: datetime


class ConversationLine(BaseModel):
    id: uuid.UUID
    kind: Literal["direct", "group", "channel"]
    name: str
    # Faux : groupe sans nom, montré avec les prénoms de ses participants.
    named: bool
    team_id: uuid.UUID | None
    general: bool
    # Conversation privée : l'autre personne.
    person_id: uuid.UUID | None
    last: LastMessage | None
    unread: int
    mentions: int
    # Fils suivis qui ont une nouveauté (canal).
    threads_unread: int
    marked_unread: bool
    pinned: bool
    # Canal : privé, fermé (lui-même ou son équipe), masqué pour soi.
    private: bool
    closed: bool
    hidden: bool
    notify: Notify


class DepartmentOut(BaseModel):
    id: uuid.UUID
    name: str


class RuleOut(BaseModel):
    kind: Literal["everyone", "employees", "shareholders", "departments"]
    departments: list[DepartmentOut]


class TeamOut(BaseModel):
    id: uuid.UUID
    kind: Literal["company", "department", "shared"]
    name: str
    # Sans logo, l'initiale sur cette couleur. `logo` change avec l'image.
    color: Literal["green", "amber", "blue", "purple", "orange", "teal", "navy"]
    logo: uuid.UUID | None
    closed: bool
    can_add_channel: bool
    # Propriétaire, déduit ou nommé : voit les réglages et tous les canaux.
    owner: bool
    can_manage: bool
    can_leave: bool
    members_create: bool
    members_call: bool
    members: list[uuid.UUID]
    owners: list[uuid.UUID]
    # Équipe commune automatique, et les membres que la règle place : ils ne se retirent pas.
    rule: RuleOut | None
    by_rule: list[uuid.UUID]
    can_change_rule: bool
    can_exclude: bool
    # Ceux que la personne peut exclure : jamais le Président (RG-44).
    excludable: list[uuid.UUID]


class Overview(BaseModel):
    me: uuid.UUID
    can_create_group: bool
    can_create_team: bool
    # Règles et pôles que la personne peut choisir pour une équipe automatique.
    team_rules: list[Literal["everyone", "employees", "shareholders", "departments"]]
    rule_departments: list[DepartmentOut]
    # Qui la règle placerait déjà (clé : la règle, ou un pôle), pour les seules règles offertes.
    rule_covers: dict[str, list[uuid.UUID]]
    read_receipts: bool
    preferences: "PreferencesOut"
    push_key: str | None
    people: list[PersonOut]
    teams: list[TeamOut]
    conversations: list[ConversationLine]
    # Groupes quittés depuis 30 jours au plus, encore lisibles jusqu'au départ.
    former: list[former.FormerGroup]
    reports_to_handle: int
    # Rappels arrivés et envois prévus qui attendent une décision.
    later: int
    # Éléments non lus du fil d'activité.
    activity: int


class UnreadOut(BaseModel):
    conversations: int


class AttachmentOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    size_bytes: int
    image: bool


class ReactionOut(BaseModel):
    reaction: str
    people: list[uuid.UUID]


class ReplyOut(BaseModel):
    id: uuid.UUID
    author_id: uuid.UUID
    excerpt: str | None


class ThreadOut(BaseModel):
    replies: int
    unread: int
    last_at: datetime
    # Les dernières personnes qui ont répondu.
    people: list[uuid.UUID]


class MessageOut(BaseModel):
    id: uuid.UUID
    seq: int
    author_id: uuid.UUID
    # Sujet d'un canal.
    title: str | None
    body: str | None
    deleted: bool
    edited: bool
    pinned: bool
    at: datetime
    reply_to: ReplyOut | None
    attachments: list[AttachmentOut]
    reactions: list[ReactionOut]
    priority: Priority
    card: cards.CardOut | None
    # Auteur d'origine d'un message transféré.
    forwarded_author: uuid.UUID | None
    saved: bool
    poll: polls.PollOut | None
    # Fil auquel appartient la réponse ; ou fil ouvert sous ce message.
    thread_id: uuid.UUID | None
    thread: ThreadOut | None


class MessagePage(BaseModel):
    messages: list[MessageOut]
    # Canal : les dernières réponses à chaque message de la page.
    replies: list[MessageOut] = []
    # Canal : lignes de rappel dont la place est dans la page.
    notices: list[topics.ReplyNotice] = []
    has_older: bool
    has_newer: bool


class ReadUntil(BaseModel):
    person_id: uuid.UUID
    seq: int


class SharedOut(BaseModel):
    """Historique d'une conversation à deux, ouvert à ce groupe par l'une des deux personnes."""

    by: uuid.UUID
    other: uuid.UUID
    at: datetime


class ConversationOut(BaseModel):
    id: uuid.UUID
    participants: list[uuid.UUID]
    can_write: bool
    why_not: str | None
    can_change: bool
    can_pin: bool
    # Fermer ou rouvrir ce canal.
    can_close: bool
    # Propriétaires d'un canal privé.
    owners: list[uuid.UUID]
    # Mentions de tous permises ici à cette personne.
    calls: list[Literal["all", "channel", "team"]]
    pinned: list[MessageOut]
    # Fils que la personne suit : les nouveautés d'abord.
    threads: list[MessageOut]
    # Sujets actifs depuis 30 jours, le plus récent d'abord.
    topics: list[topics.TopicOut]
    # Canal d'un pôle : le pôle, et les onglets de Jini ouverts à cette personne.
    department_id: uuid.UUID | None
    tabs: list[tabs.Tab]
    # « Vu » : vide si la personne l'a désactivé pour elle-même (réciproque), et dans un canal.
    read_until: list[ReadUntil]
    # Vide aussi pour qui est arrivé sans l'historique.
    shared: SharedOut | None


class ConversationRef(BaseModel):
    id: uuid.UUID


class PresenceOut(BaseModel):
    online: list[uuid.UUID]


class Hit(BaseModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    thread_id: uuid.UUID | None
    author_id: uuid.UUID
    title: str | None
    excerpt: str
    at: datetime


class SearchOut(BaseModel):
    hits: list[Hit]
    # Faux : les messages les plus anciens n'ont pas été parcourus.
    complete: bool


class Done(BaseModel):
    done: bool = True


class DirectIn(BaseModel):
    person_id: uuid.UUID


class GroupIn(BaseModel):
    name: Name | None = None
    people: list[uuid.UUID] = Field(min_length=1, max_length=100)


class ExtendIn(BaseModel):
    people: list[uuid.UUID] = Field(min_length=1, max_length=100)
    share_history: bool = False


class NameIn(BaseModel):
    name: Name


class ParticipantIn(BaseModel):
    person_id: uuid.UUID
    share_history: bool


class PersonIn(BaseModel):
    person_id: uuid.UUID


class MessageIn(BaseModel):
    title: Title = ""
    body: str = Field(default="", max_length=MAX_BODY)
    reply_to: uuid.UUID | None = None
    attachments: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_FILES)
    priority: Priority = "normal"
    card: cards.CardIn | None = None
    thread_id: uuid.UUID | None = None


class EditIn(BaseModel):
    # Absent : le titre ne change pas ; vide : il est retiré.
    title: Title | None = None
    body: str = Field(min_length=1, max_length=MAX_BODY)


class ReactionIn(BaseModel):
    reaction: Literal["like", "heart", "laugh", "surprise", "sad", "thanks", "done", "seen"]
    active: bool


class PinIn(BaseModel):
    pinned: bool


class ReadIn(BaseModel):
    seq: Seq
    thread_id: uuid.UUID | None = None


class StateIn(BaseModel):
    notify: Notify | None = None
    hidden: bool | None = None
    pinned: bool | None = None
    unread: bool | None = None


Section = Literal["quick", "favorites", "talks"]


class PreferencesIn(BaseModel):
    """Seul ce qui est donné change."""

    model_config = ConfigDict(extra="forbid")

    read_receipts: bool | None = None
    enter_sends: bool | None = None
    density: Literal["airy", "compact"] | None = None
    opening: Literal["last_read", "newest"] | None = None
    show_excerpt: bool | None = None
    show_time: bool | None = None
    folded: list[Section] | None = Field(default=None, max_length=3)


class PreferencesOut(BaseModel):
    enter_sends: bool = True
    density: Literal["airy", "compact"] = "airy"
    opening: Literal["last_read", "newest"] = "last_read"
    show_excerpt: bool = True
    show_time: bool = True
    folded: list[Section] = []


class SearchIn(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
    conversation_id: uuid.UUID | None = None


class DeviceIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    public_key: str = Field(max_length=200)
    auth_secret: str = Field(max_length=64)
    # Vrai : reprise par la page à l'ouverture d'une session, sans geste de la personne.
    resume: bool = False


class DeviceOut(BaseModel):
    # Faux : coupé partout par la personne ou par le déblocage du compte ; il faut le réactiver.
    active: bool


class DeviceRef(BaseModel):
    endpoint: str = Field(max_length=1000, pattern=r"^[!-~]+$")


# --- Aides ---


def _fold(text: str) -> str:
    """Pour chercher sans tenir compte des accents ni des majuscules."""
    return "".join(
        c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c)
    )


def _excerpt(text: str | None) -> str | None:
    if text is None:
        return None
    line = one_line(text)
    return line if len(line) <= EXCERPT else line[: EXCERPT - 1] + "…"


def _receipts_on(db: Session, user_id: uuid.UUID) -> bool:
    found = db.get(MessagingPreference, user_id)
    return found is None or found.read_receipts


def _preferences(db: Session, user_id: uuid.UUID) -> PreferencesOut:
    found = db.get(MessagingPreference, user_id)
    if found is None:
        return PreferencesOut()
    return PreferencesOut.model_validate(found, from_attributes=True)


def _statuses(db: Session, box: Cipher, at: datetime) -> dict[uuid.UUID, StatusOut]:
    """Statuts en cours : passé son terme, un statut n'est plus rendu, avant même son effacement."""
    found = {}
    # Ces colonnes seulement : le reste de la ligne d'une personne ne concerne pas les autres.
    for user_id, status, until in db.execute(
        select(
            MessagingPreference.user_id,
            MessagingPreference.status,
            MessagingPreference.status_until,
        ).where(MessagingPreference.status_until > at)
    ):
        shown = reveal(box, status, user_id)
        if shown and until:
            found[user_id] = StatusOut(text=shown, until=until)
    return found


def messages_out(
    request: Request,
    db: Session,
    session: CurrentSession,
    rows: Sequence[Message],
    hidden_until: int,
) -> list[MessageOut]:
    box = cipher(request)
    shown_rows = [r for r in rows if r.deleted_at is None]
    ids = [r.id for r in shown_rows]
    refs = {r.id: (r.card_kind, r.card_id) for r in shown_rows if r.card_kind and r.card_id}
    contents = cards.visible(request, db, session, refs.values())
    authors = {
        mid: author
        for mid, author in db.execute(
            select(Message.id, Message.author_id).where(
                Message.id.in_([r.forwarded_from for r in shown_rows if r.forwarded_from])
            )
        )
    }
    opened = threads.summaries(db, session.user_id, [r.id for r in rows if r.thread_id is None])
    said = threads.repliers(db, list(opened), REPLIERS)
    asked = polls.polls_of(db, box, ids, now(request))
    saved = set(
        db.scalars(
            select(SavedMessage.message_id).where(
                SavedMessage.user_id == session.user_id,
                SavedMessage.active,
                SavedMessage.message_id.in_(ids),
            )
        )
    )
    files: dict[uuid.UUID, list[AttachmentOut]] = {}
    for f in db.scalars(
        select(Attachment)
        .where(Attachment.message_id.in_(ids), Attachment.erased_at.is_(None))
        .order_by(Attachment.uploaded_at, Attachment.id)
    ):
        if f.message_id is not None:
            files.setdefault(f.message_id, []).append(_attachment_out(box, f))
    reactions: dict[uuid.UUID, dict[str, list[uuid.UUID]]] = {}
    for r in db.scalars(
        select(Reaction)
        .where(Reaction.message_id.in_(ids), Reaction.active)
        .order_by(Reaction.user_id)
    ):
        reactions.setdefault(r.message_id, {}).setdefault(r.reaction, []).append(r.user_id)
    cited = {
        m.id: m
        for m in db.scalars(
            select(Message).where(Message.id.in_([r.reply_to for r in rows if r.reply_to]))
        )
    }

    def reply(row: Message) -> ReplyOut | None:
        source = cited.get(row.reply_to) if row.reply_to and row.deleted_at is None else None
        if source is None:
            return None
        # Citation d'un message d'avant l'arrivée de la personne : son texte reste caché.
        hidden = source.seq <= hidden_until
        shown = None if hidden else body_of(box, source)
        if shown is not None:
            shown = headed(title_of(box, source), shown)
        return ReplyOut(id=source.id, author_id=source.author_id, excerpt=_excerpt(shown))

    return [
        MessageOut(
            id=row.id,
            seq=row.seq,
            author_id=row.author_id,
            title=title_of(box, row),
            body=body_of(box, row),
            deleted=row.deleted_at is not None,
            edited=row.edited_at is not None and row.deleted_at is None,
            pinned=row.pinned_at is not None,
            at=row.created_at,
            reply_to=reply(row),
            attachments=files.get(row.id, []),
            reactions=[
                ReactionOut(reaction=code, people=reactions[row.id][code])
                for code in policy.REACTIONS
                if code in reactions.get(row.id, {})
            ],
            priority=row.priority if row.deleted_at is None else "normal",  # type: ignore[arg-type]
            card=cards.CardOut(content=contents.get(refs[row.id])) if row.id in refs else None,
            forwarded_author=authors.get(row.forwarded_from)
            if row.forwarded_from and row.deleted_at is None
            else None,
            saved=row.id in saved,
            poll=asked.get(row.id),
            thread_id=row.thread_id,
            thread=ThreadOut(
                replies=t.replies, unread=t.unread, last_at=t.last_at, people=said.get(row.id, [])
            )
            if (t := opened.get(row.id))
            else None,
        )
        for row in rows
    ]


def _attachment_out(box: Cipher, row: Attachment) -> AttachmentOut:
    return AttachmentOut(
        id=row.id,
        name=reveal(box, row.name, row.id) or "Fichier",
        kind=row.kind,
        size_bytes=row.size_bytes,
        image=FileKind(row.kind) in IMAGES,
    )


def _unread(
    db: Session, me: uuid.UUID, ids: Sequence[uuid.UUID]
) -> tuple[dict[uuid.UUID, int], dict[uuid.UUID, int]]:
    """Messages non lus, et ceux qui mentionnent la personne, par conversation."""
    new = (
        select(Message.conversation_id, func.count())
        .join(
            ConversationState,
            (ConversationState.conversation_id == Message.conversation_id)
            & (ConversationState.user_id == me),
        )
        .where(
            Message.conversation_id.in_(ids),
            Message.seq > ConversationState.read_until,
            Message.author_id != me,
            Message.deleted_at.is_(None),
            # Un fil a ses propres non lus (`threads.unread`).
            Message.thread_id.is_(None),
        )
        .group_by(Message.conversation_id)
    )
    # Un canal masqué ne compte plus qu'une mention en personne.
    called = new.join(Mention, (Mention.message_id == Message.id) & (Mention.user_id == me)).where(
        or_(~Mention.everyone, ~ConversationState.hidden)
    )
    return (
        {cid: count for cid, count in db.execute(new)},
        {cid: count for cid, count in db.execute(called)},
    )


# --- Liste et présence ---


def _known_before(
    db: Session,
    me: policy.Person,
    hidden: Mapping[uuid.UUID, int],
    people: Mapping[uuid.UUID, policy.Person],
    at: datetime,
) -> set[uuid.UUID]:
    """Anciens comptes dont le nom reste utile : ils ont pris part à ces conversations, ou à un
    signalement que la personne traite."""
    # Là où l'historique lui est caché, seulement qui était là, ou a écrit, depuis son arrivée.
    whole = [cid for cid, until in hidden.items() if until == 0]
    parts = [(cid, until) for cid, until in hidden.items() if until]
    wrote = or_(
        Message.conversation_id.in_(whole),
        *(and_(Message.conversation_id == cid, Message.seq > until) for cid, until in parts),
    )
    present = or_(
        Participant.conversation_id.in_(whole),
        *(
            and_(
                Participant.conversation_id == cid,
                or_(Participant.left_at.is_(None), Participant.left_seq > until),
            )
            for cid, until in parts
        ),
    )
    found = set(db.scalars(select(Message.author_id).where(wrote).distinct()))
    found |= set(db.scalars(select(Participant.user_id).where(present)))
    return found | former.authors(db, me, at) | concerned(db, me.id, people.values())


# Couleur des équipes créées par Jini ; une équipe commune choisit la sienne.
FIXED_COLORS = {"company": "navy", "department": "blue", "shared": "green"}


def _team_out(
    row: Team,
    team: policy.Team,
    name: str,
    me: policy.Person,
    people: Mapping[uuid.UUID, policy.Person],
    departments: list[DepartmentOut],
) -> TeamOut:
    owners = [uid for uid, p in people.items() if policy.owns_team(p, team)]
    can_exclude = (team.automatic or bool(team.excluded)) and policy.may_exclude(me, team).allowed
    return TeamOut(
        id=row.id,
        kind=team.kind,  # type: ignore[arg-type]
        name=name,
        color=row.color or FIXED_COLORS[team.kind],  # type: ignore[arg-type]
        logo=row.logo_file_id,
        closed=team.closed,
        can_add_channel=policy.may_create_channel(me, team).allowed,
        owner=me.id in owners,
        can_manage=policy.may_manage_team(me, team).allowed,
        can_leave=team.kind == "shared"
        and policy.may_be_removed(me, team).allowed
        and policy.may_step_down(me.id, frozenset(owners)).allowed,
        members_create=team.members_create,
        members_call=team.members_call,
        members=[uid for uid, p in people.items() if policy.in_team(p, team)],
        owners=owners,
        rule=RuleOut(
            kind=team.rule,  # type: ignore[arg-type]
            departments=[d for d in departments if d.id in team.departments],
        )
        if team.rule
        else None,
        by_rule=[
            uid
            for uid, p in people.items()
            if policy.in_team(p, team) and policy.follows_rule(p, team)
        ],
        can_change_rule=policy.may_change_rule(me, team, None).allowed,
        can_exclude=can_exclude,
        excludable=[
            uid
            for uid, p in people.items()
            if can_exclude
            and policy.in_team(p, team)
            and policy.may_be_excluded(p, me, team).allowed
        ],
    )


@router.get("", response_model=Overview)
def overview(request: Request, session: Reader, db: DB) -> Overview:
    overview_limit.hit(str(session.user_id))
    at = now(request)
    box = cipher(request)
    service.ensure_teams(db, at)
    me = service.person(db, session.user_id, at)
    known, people = names(db), service.everyone(db, at)
    seen = service.visible_conversations(db, me)
    states = service.states(db, me.id, seen)
    ids = [s.row.id for s in seen]
    hidden = {s.row.id: s.hidden_until for s in seen}

    last: dict[uuid.UUID, Message] = {}
    newest = (
        select(func.max(Message.seq))
        .where(Message.conversation_id.in_(ids), Message.thread_id.is_(None))
        .group_by(Message.conversation_id)
    )
    for m in db.scalars(select(Message).where(Message.seq.in_(newest))):
        if m.seq > hidden[m.conversation_id]:
            last[m.conversation_id] = m
    with_files = set(
        db.scalars(
            select(Attachment.message_id).where(
                Attachment.message_id.in_([m.id for m in last.values() if m.deleted_at is None])
            )
        )
    )
    unread, called = _unread(db, me.id, ids)
    in_threads: dict[uuid.UUID, int] = {}
    for thread in threads.unread(db, me.id, ids):
        in_threads[thread.conversation] = in_threads.get(thread.conversation, 0) + 1
        called[thread.conversation] = called.get(thread.conversation, 0) + thread.mentions

    unnamed = {uid for s in seen if s.row.name is None for uid in s.rule.participants}
    given = service.given_names(db, unnamed)

    def title(s: service.Seen, other: uuid.UUID | None) -> str:
        if other:
            return known.get(other, FORMER)
        return service.group_title(s.row, s.rule.participants, me.id, given)

    def last_of(row: Conversation) -> LastMessage | None:
        m = last.get(row.id)
        if m is None:
            return None
        return LastMessage(
            author_id=m.author_id,
            excerpt=_excerpt(push.plain(headed(title_of(box, m), body_of(box, m) or ""), known))
            or None,
            has_files=m.id in with_files,
            has_card=m.card_kind is not None and m.deleted_at is None,
            at=m.created_at,
        )

    lines = []
    for s in seen:
        other = service.counterpart(s, me.id)
        state = states[s.row.id]
        lines.append(
            ConversationLine(
                id=s.row.id,
                kind="channel" if s.rule.is_channel else s.row.kind,  # type: ignore[arg-type]
                name=title(s, other),
                named=s.row.name is not None or other is not None,
                team_id=s.row.team_id,
                general=s.row.general,
                person_id=other,
                last=last_of(s.row),
                unread=unread.get(s.row.id, 0),
                mentions=called.get(s.row.id, 0),
                threads_unread=in_threads.get(s.row.id, 0),
                marked_unread=state.unread,
                pinned=state.pinned,
                private=s.row.kind == "private",
                closed=s.rule.closed or (s.rule.team is not None and s.rule.team.closed),
                hidden=state.hidden,
                notify=state.notify or policy.default_level(s.row.kind),  # type: ignore[arg-type]
            )
        )
    departments = [
        DepartmentOut(id=d.id, name=d.name)
        for d in db.scalars(select(Department).where(Department.active).order_by(Department.name))
    ]
    my_teams = service.teams_of(db, me)
    team_rows = {row.id: row for row in db.scalars(select(Team).where(Team.id.in_(my_teams)))}
    team_lines = [
        _team_out(team_rows[tid], team, name, me, people, departments)
        for tid, (team, name) in my_teams.items()
        if policy.in_team(me, team)
    ]
    allowed_departments = [
        d for d in departments if policy.may_set_rule(me, "departments", {d.id}).allowed
    ]
    team_rules = [
        rule
        for rule in policy.RULES
        if (rule == "departments" and allowed_departments)
        or policy.may_set_rule(me, rule, ()).allowed
    ]
    rule_covers = {
        rule: [uid for uid, p in people.items() if policy.covers(rule, p)]
        for rule in team_rules
        if rule != "departments"
    } | {
        str(d.id): [uid for uid, p in people.items() if policy.covers("departments", p, {d.id})]
        for d in allowed_departments
    }
    settings: Settings = request.app.state.settings
    profiles = db.scalars(
        select(PersonProfile)
        .where(
            PersonProfile.user_id.in_({me.id, *people, *_known_before(db, me, hidden, people, at)})
        )
        .order_by(PersonProfile.given_name, PersonProfile.family_name)
    ).all()
    photos = current_photos(db, [p.user_id for p in profiles if p.user_id in people])
    statuses = _statuses(db, box, at)
    # L'annuaire est ouvert à tous (SPEC §6.A). D'un ancien compte, seulement le nom, et
    # seulement s'il a écrit là où la personne lit.
    return Overview(
        me=me.id,
        can_create_group=policy.may_create_group(me).allowed,
        can_create_team=policy.may_create_team(me).allowed,
        team_rules=team_rules,  # type: ignore[arg-type]
        rule_covers=rule_covers,
        rule_departments=allowed_departments,
        read_receipts=_receipts_on(db, me.id),
        preferences=_preferences(db, me.id),
        push_key=push.public_key(settings),
        people=[
            PersonOut(
                id=profile.user_id,
                given_name=profile.given_name,
                family_name=profile.family_name,
                photo=photos[profile.user_id].id if profile.user_id in photos else None,
                contact=profile.user_id in people
                and policy.may_contact(me, people[profile.user_id]),
                member=profile.user_id in people,
                status=statuses.get(profile.user_id)
                if profile.user_id == me.id
                or (profile.user_id in people and policy.may_contact(me, people[profile.user_id]))
                else None,
                functions=[
                    f.value
                    for f in Function
                    if profile.user_id in people and f.value in people[profile.user_id].roles
                ],
            )
            for profile in profiles
        ],
        teams=team_lines,
        conversations=lines,
        former=former.groups(db, me, at),
        reports_to_handle=len(waiting_reports(db, me.id, people.values())),
        later=later.to_look_at(db, me, seen),
        activity=activity.count(db, me, at, seen),
    )


@router.get("/unread", response_model=UnreadOut)
def unread_count(request: Request, session: Reader, db: DB) -> UnreadOut:
    """Compteur du menu : conversations qui attendent une lecture. Sans notification, seule une
    mention compte ; masqué, seule une mention en personne."""
    me = service.person(db, session.user_id, now(request))
    seen = service.visible_conversations(db, me)
    states = service.states(db, me.id, seen)
    ids = [s.row.id for s in seen]
    unread, called = _unread(db, me.id, ids)
    waiting, mentioned = set(unread), set(called)
    for thread in threads.unread(db, me.id, ids):
        waiting.add(thread.conversation)
        if thread.mentions:
            mentioned.add(thread.conversation)
    return UnreadOut(
        conversations=sum(
            1
            for cid, state in states.items()
            if state.unread
            or cid in mentioned
            or (cid in waiting and state.notify != "none" and not state.hidden)
        )
    )


@router.get("/presence", response_model=PresenceOut)
def presence(request: Request, session: Reader, db: DB) -> PresenceOut:
    """Qui est en ligne, parmi les personnes à qui l'on peut écrire. Jamais enregistré."""
    at = now(request)
    me = service.person(db, session.user_id, at)
    online = hub(request).online() - {me.id}
    return PresenceOut(
        online=sorted(
            uid for uid, p in service.people(db, online, at).items() if policy.may_contact(me, p)
        )
    )


# --- Conversations ---


@router.post("/direct", response_model=ConversationRef)
def direct(request: Request, data: DirectIn, session: Writer, db: DB) -> ConversationRef:
    at = now(request)
    me = service.person(db, session.user_id, at)
    if not policy.may_contact(me, service.person(db, data.person_id, at)):
        # Même réponse pour une personne inconnue.
        raise refused(403, "messaging_refused", "Vous ne pouvez pas écrire à cette personne.")
    return ConversationRef(id=service.open_direct(db, me.id, data.person_id, at))


@router.post("/groups", response_model=ConversationRef, status_code=201)
def create_group(request: Request, data: GroupIn, session: Writer, db: DB) -> ConversationRef:
    at = now(request)
    me = service.person(db, session.user_id, at)
    check(policy.may_create_group(me))
    act_limit.hit(str(me.id))
    row = Conversation(kind="group", name=data.name, created_by=me.id, created_at=at)
    return _open_group(db, row, me.id, set(data.people) - {me.id}, at)


def _open_group(
    db: Session, row: Conversation, by: uuid.UUID, others: set[uuid.UUID], at: datetime
) -> ConversationRef:
    for person in service.people(db, others, at).values():
        check(policy.may_join_group(person))
    db.add(row)
    db.flush()
    for uid in [by, *others]:
        service.add_participant(db, row.id, uid, by=by, at=at)
    service.announce(db, "conversation", row.id, by=by)
    return ConversationRef(id=row.id)


@router.post(
    "/conversations/{conversation_id}/extend", response_model=ConversationRef, status_code=201
)
def extend(
    request: Request, conversation_id: uuid.UUID, data: ExtendIn, session: Writer, db: DB
) -> ConversationRef:
    """Ajouter des personnes à une conversation à deux : un nouveau groupe, sans nom. L'autre
    personne y est, et voit en tête du groupe que l'historique est partagé."""
    me = service.person(db, session.user_id, now(request))
    # Seul sur la conversation : un message en cours d'envoi est avant ou après le partage.
    seen = settled(db, me, conversation_id)
    at = now(request)
    check(policy.may_extend(me, seen.rule))
    other = service.counterpart(seen, me.id)
    added = set(data.people) - {me.id, other}
    if other is None or not added:
        raise refused(422, "nobody_to_add", "Choisissez au moins une autre personne.")
    row = Conversation(kind="group", created_by=me.id, created_at=at)
    last = service.last_seq(db, seen.row.id)
    if data.share_history and last:
        row.shared_from, row.shared_until = seen.row.id, last
    created = _open_group(db, row, me.id, {other, *added}, at)
    if row.shared_from is not None:
        record_event(
            db,
            category=Category.SECURITY,
            action="message_history.shared",
            actor_id=me.id,
            resource_type="conversation",
            resource_id=row.id,
            occurred_at=at,
            context=Context(
                ip_address=request.client.host if request.client else None,
                user_agent=request.headers.get("user-agent"),
            ),
        )
    return created


@router.post("/conversations/{conversation_id}/name", response_model=Done)
def rename(
    request: Request, conversation_id: uuid.UUID, data: NameIn, session: Writer, db: DB
) -> Done:
    me = service.person(db, session.user_id, now(request))
    seen = settled(db, me, conversation_id)
    check(policy.may_change_participants(me, seen.rule))
    if seen.row.kind != "group":
        raise refused(409, "messaging_refused", "Le nom d'un canal ne change pas.")
    seen.row.name = data.name
    service.announce(db, "conversation", seen.row.id, by=me.id)
    return Done()


def _audit_member(
    request: Request,
    db: Session,
    what: str,
    channel: uuid.UUID,
    by: uuid.UUID,
    person: uuid.UUID,
    at: datetime,
) -> None:
    ownership.audit(
        db,
        f"message_channel.{what}",
        channel,
        at,
        by=by,
        kind="message_channel",
        context=Context(
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        ),
        user_id=person,
    )


@router.post("/conversations/{conversation_id}/participants", response_model=Done)
def add_participant(
    request: Request, conversation_id: uuid.UUID, data: ParticipantIn, session: Writer, db: DB
) -> Done:
    me = service.person(db, session.user_id, now(request))
    seen = settled(db, me, conversation_id)
    at = now(request)
    check(policy.may_change_participants(me, seen.rule))
    person = service.person(db, data.person_id, at)
    if seen.rule.team is not None:
        if not policy.in_team(person, seen.rule.team):
            raise refused(
                403, "messaging_refused", "Un canal privé réunit des membres de l'équipe."
            )
        if seen.rule.closed or seen.rule.team.closed:
            raise refused(409, "channel_closed", "Ce canal est fermé.")
        # Un canal montre tout son historique à qui y entre.
        share = True
    else:
        check(policy.may_join_group(person))
        # Qui n'a pas tout l'historique ne peut pas l'ouvrir à un autre.
        share = data.share_history and seen.hidden_until == 0
        source = former.shared_source(db, me, seen)
        if share and source is not None:
            check(policy.may_open_shared(me, service.pair_of(source)))
    added = service.add_participant(
        db, seen.row.id, person.id, by=me.id, at=at, share_history=share
    )
    if added and seen.rule.team is not None:
        _audit_member(request, db, "member_added", seen.row.id, me.id, person.id, at)
    service.announce(db, "conversation", seen.row.id, by=me.id)
    return Done()


@router.post("/conversations/{conversation_id}/participants/remove", response_model=Done)
def remove_participant(
    request: Request, conversation_id: uuid.UUID, data: PersonIn, session: Writer, db: DB
) -> Done:
    """Quitter un groupe ou un canal privé, ou en retirer quelqu'un."""
    me = service.person(db, session.user_id, now(request))
    seen = settled(db, me, conversation_id)
    # Pris après l'attente : une correction déjà enregistrée date d'avant le départ.
    at = now(request)
    if seen.row.kind not in ("group", "private") or data.person_id != me.id:
        check(policy.may_change_participants(me, seen.rule))
    if service.remove_participant(db, seen.row.id, data.person_id, at):
        if seen.row.kind == "private":
            _audit_member(request, db, "member_removed", seen.row.id, me.id, data.person_id, at)
            # Dernier propriétaire parti : un autre le devient, ou le canal se ferme.
            ownership.settle_channel(db, seen.row.id, at)
        service.announce(db, "conversation", seen.row.id, by=me.id, removed=str(data.person_id))
    return Done()


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def detail(
    request: Request, conversation_id: uuid.UUID, session: Reader, db: DB
) -> ConversationOut:
    at = now(request)
    me = service.person(db, session.user_id, at)
    seen = conversation(db, me, conversation_id)
    channel = seen.rule.is_channel
    participants = service.readers(db, seen.row.id, at) if channel else set(seen.rule.participants)
    write = service.may_write(db, me, seen, at)
    pinned = db.scalars(
        select(Message)
        .where(
            Message.conversation_id == seen.row.id,
            Message.pinned_at.is_not(None),
            Message.deleted_at.is_(None),
            Message.seq > seen.hidden_until,
        )
        .order_by(Message.pinned_at.desc())
        .limit(PAGE)
    ).all()
    followed: list[MessageOut] = []
    if channel:
        order = [t.root for t in threads.followed(db, me.id, seen.row.id, FOLLOWED)]
        roots = {m.id: m for m in db.scalars(select(Message).where(Message.id.in_(order)))}
        followed = messages_out(request, db, session, [roots[i] for i in order], seen.hidden_until)
    read_until: list[ReadUntil] = []
    if not channel and _receipts_on(db, me.id):
        silent = set(
            db.scalars(
                select(MessagingPreference.user_id).where(~MessagingPreference.read_receipts)
            )
        )
        read_until = [
            ReadUntil(person_id=s.user_id, seq=s.read_until)
            for s in db.scalars(
                select(ConversationState).where(
                    ConversationState.conversation_id == seen.row.id,
                    ConversationState.user_id.in_(participants - silent - {me.id}),
                )
            )
        ]
    department = seen.rule.team.department if seen.rule.team else None
    source = former.shared_source(db, me, seen)
    return ConversationOut(
        id=seen.row.id,
        participants=sorted(participants),
        can_write=write.allowed,
        why_not=None if write.allowed else write.reason,
        can_change=policy.may_change_participants(me, seen.rule).allowed,
        can_pin=policy.may_pin(me, seen.rule).allowed,
        can_close=policy.may_close_channel(me, seen.rule).allowed,
        owners=sorted(seen.rule.owners),
        calls=[word for word in policy.CALLS if policy.may_call(me, seen.rule, word).allowed],  # type: ignore[misc]
        pinned=messages_out(request, db, session, pinned, seen.hidden_until),
        threads=followed,
        topics=topics.topics(
            db, cipher(request), me.id, seen, topics.ACTIVE, at - policy.TOPIC_ACTIVE
        )[0]
        if channel
        else [],
        department_id=department,
        tabs=tabs.tabs_of(db, session, department, at),
        read_until=read_until,
        shared=SharedOut(
            by=seen.row.created_by,
            other=service.direct_other(source, seen.row.created_by),
            at=seen.row.created_at,
        )
        if source and seen.row.created_by
        else None,
    )


@router.post("/conversations/{conversation_id}/state", response_model=Done)
def change_state(
    request: Request, conversation_id: uuid.UUID, data: StateIn, session: Writer, db: DB
) -> Done:
    """Notifications, canal masqué, épinglée en haut, marquée comme non lue : pour soi seulement."""
    me = service.person(db, session.user_id, now(request))
    seen = conversation(db, me, conversation_id)
    values = data.model_dump(exclude_none=True)
    if data.hidden and not seen.rule.is_channel:
        raise refused(422, "not_a_channel", "Seul un canal se masque.")
    if data.notify is not None:
        # Lu par la version précédente du code, si elle est relancée.
        values["muted"] = data.notify == "none"
    if values:
        service.states(db, me.id, [seen])
        service.set_state(db, seen.row.id, me.id, **values)
    return Done()


@router.post("/conversations/{conversation_id}/read", response_model=Done)
def mark_read(
    request: Request, conversation_id: uuid.UUID, data: ReadIn, session: Writer, db: DB
) -> Done:
    me = service.person(db, session.user_id, now(request))
    seen = conversation(db, me, conversation_id)
    if data.thread_id is not None:
        threads.mark_read(db, me.id, _root(db, me, seen, data.thread_id).id, data.seq)
        return Done()
    until = min(data.seq, service.last_seq(db, seen.row.id))
    service.set_state(db, seen.row.id, me.id, read_until=until, unread=False)
    if not seen.rule.is_channel and _receipts_on(db, me.id):
        service.announce(db, "read", seen.row.id, by=me.id)
    return Done()


@router.post("/read", response_model=Done)
def mark_all_read(request: Request, session: Writer, db: DB) -> Done:
    """« Tout marquer comme lu » : mes conversations et les fils que je suis, rien d'autre."""
    me = service.person(db, session.user_id, now(request))
    seen = service.visible_conversations(db, me)
    states = service.states(db, me.id, seen)
    ids = [s.row.id for s in seen]
    unread, _ = _unread(db, me.id, ids)
    receipts = _receipts_on(db, me.id)
    for one in seen:
        if one.row.id not in unread and not states[one.row.id].unread:
            continue
        until = service.last_seq(db, one.row.id)
        service.set_state(db, one.row.id, me.id, read_until=until, unread=False)
        if receipts and not one.rule.is_channel:
            service.announce(db, "read", one.row.id, by=me.id)
    for thread in threads.unread(db, me.id, ids):
        threads.mark_read(db, me.id, thread.root, 2**63 - 1)
    return Done()


@router.post(
    "/conversations/{conversation_id}/typing",
    response_model=Done,
    dependencies=[Depends(typing_limit)],
)
def typing(request: Request, conversation_id: uuid.UUID, session: Writer, db: DB) -> Done:
    """« … est en train d'écrire » : un événement, rien en base. À deux ou en groupe
    seulement : dans un canal, il dérangerait toute l'équipe (porteur, 23/12/2026)."""
    at = now(request)
    me = service.person(db, session.user_id, at)
    seen = conversation(db, me, conversation_id)
    seen = writable(db, me, seen, at)
    if not seen.rule.is_channel:
        service.announce(db, "typing", seen.row.id, by=me.id)
    return Done()


# --- Messages ---


@router.get("/conversations/{conversation_id}/messages", response_model=MessagePage)
def messages(
    request: Request,
    conversation_id: uuid.UUID,
    session: Reader,
    db: DB,
    before: Seq | None = None,
    after: Seq | None = None,
    around: uuid.UUID | None = None,
    thread: uuid.UUID | None = None,
) -> MessagePage:
    """Les plus récents ; ou ceux d'avant, d'après, ou autour d'un message. `thread` : un fil, son
    premier message compris ; sinon la conversation sans ses fils."""
    me = service.person(db, session.user_id, now(request))
    seen = conversation(db, me, conversation_id)
    if thread is None:
        part: ColumnElement[bool] = Message.thread_id.is_(None)
    else:
        root = _root(db, me, seen, thread)
        part = or_(Message.id == root.id, Message.thread_id == root.id)
    base = select(Message).where(
        Message.conversation_id == seen.row.id, Message.seq > seen.hidden_until, part
    )
    if around is not None:
        target, _ = message(db, me, around)
        if target.conversation_id != seen.row.id or thread not in (target.thread_id, target.id):
            raise refused(404, "message_not_found", "Message introuvable.")
        older = db.scalars(
            base.where(Message.seq <= target.seq).order_by(Message.seq.desc()).limit(PAGE // 2)
        ).all()
        newer = db.scalars(
            base.where(Message.seq > target.seq).order_by(Message.seq).limit(PAGE // 2)
        ).all()
        rows = [*reversed(older), *newer]
    elif after is not None:
        rows = list(db.scalars(base.where(Message.seq > after).order_by(Message.seq).limit(PAGE)))
    else:
        older_only = base.where(Message.seq < before) if before is not None else base
        rows = list(reversed(db.scalars(older_only.order_by(Message.seq.desc()).limit(PAGE)).all()))

    def exists(condition: object) -> bool:
        return db.scalar(base.where(condition).limit(1)) is not None  # type: ignore[arg-type]

    replies = (
        threads.latest(db, [r.id for r in rows], REPLIES, seen.hidden_until)
        if thread is None and seen.rule.is_channel
        else []
    )
    has_older = bool(rows) and exists(Message.seq < rows[0].seq)
    has_newer = bool(rows) and exists(Message.seq > rows[-1].seq)
    notices = []
    if thread is None and seen.rule.is_channel:
        # Pages bout à bout : chaque ligne de rappel est dans une seule.
        start = rows[0].seq if has_older else 0
        end = rows[-1].seq if has_newer else None
        if around is None and after is not None:
            start = after
        elif around is None and before is not None:
            end = before
        notices = topics.notices(db, cipher(request), seen, start, end)
    return MessagePage(
        messages=messages_out(request, db, session, rows, seen.hidden_until),
        replies=messages_out(request, db, session, replies, seen.hidden_until),
        notices=notices,
        has_older=has_older,
        has_newer=has_newer,
    )


def _root(db: Session, me: policy.Person, seen: service.Seen, message_id: uuid.UUID) -> Message:
    """Premier message d'un fil de cette conversation ; une réponse n'ouvre pas de second fil."""
    check(policy.may_open_thread(seen.rule))
    row, _ = message(db, me, message_id)
    if row.conversation_id != seen.row.id or row.thread_id is not None:
        raise refused(404, "message_not_found", "Message introuvable.")
    return row


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=MessageOut,
    status_code=201,
    dependencies=[Depends(send_limit)],
)
def send(
    request: Request,
    conversation_id: uuid.UUID,
    data: MessageIn,
    session: Writer,
    db: DB,
    background: BackgroundTasks,
) -> MessageOut:
    at = now(request)
    box = cipher(request)
    me = service.person(db, session.user_id, at)
    seen = conversation(db, me, conversation_id)
    seen = writable(db, me, seen, at)
    body = clean_text(data.body)
    wanted = list(dict.fromkeys(data.attachments))
    if not body and not wanted and data.card is None:
        raise refused(422, "message_empty", "Écrivez un message ou joignez un fichier.")
    check(service.may_call(me, seen, body))
    root = _root(db, me, seen, data.thread_id) if data.thread_id else None
    if data.title:
        check(policy.may_have_title(seen.rule, reply=root is not None))
    if data.reply_to is not None:
        cited, _ = message(db, me, data.reply_to)
        elsewhere = cited.conversation_id != seen.row.id or (
            cited.thread_id != data.thread_id and cited.id != data.thread_id
        )
        if elsewhere or cited.deleted_at is not None:
            raise refused(404, "message_not_found", "Message introuvable.")
    files = db.scalars(
        select(Attachment)
        .where(
            Attachment.id.in_(wanted),
            Attachment.uploaded_by == me.id,
            Attachment.message_id.is_(None),
            Attachment.erased_at.is_(None),
        )
        .with_for_update()
    ).all()
    if len(files) != len(wanted):
        raise refused(404, "attachment_not_found", "Fichier introuvable.")
    if data.card is not None and not cards.visible(
        request, db, session, [(data.card.kind, data.card.id)]
    ):
        # La même réponse pour une fiche inconnue et pour celle d'autrui.
        raise refused(404, "card_not_found", "Élément introuvable.")
    identifier = uuid.uuid4()
    row = Message(
        id=identifier,
        conversation_id=seen.row.id,
        author_id=me.id,
        kind="file" if wanted and not body else "text",
        body=box.encrypt(body.encode(), identifier),
        title=seal_title(box, data.title, identifier),
        reply_to=data.reply_to,
        priority=data.priority,
        card_kind=data.card.kind if data.card else None,
        card_id=data.card.id if data.card else None,
        thread_id=root.id if root else None,
        created_at=at,
    )
    db.add(row)
    db.flush()
    for f in files:
        f.message_id = row.id
    delivery.mention(db, seen, row, body, at)
    deliver(request, db, seen, row, body, background, at)
    return messages_out(request, db, session, [row], seen.hidden_until)[0]


def deliver(
    request: Request,
    db: Session,
    seen: service.Seen,
    row: Message,
    body: str,
    background: BackgroundTasks,
    at: datetime,
) -> None:
    """Un message vient d'être écrit : lu par son auteur, annoncé, notifié."""
    notice = delivery.announce(db, cipher(request), seen, row, body)
    background.add_task(
        push.send_message,
        engine_for(request.app.state.settings, request.app.state),
        request.app.state.settings,
        notice.message_id,
        title=notice.title,
        preview=notice.preview,
        at=at,
    )


def _own_message(
    db: Session, me: policy.Person, message_id: uuid.UUID, at: datetime
) -> tuple[Message, service.Seen]:
    row, seen = locked_message(db, me, message_id, at)
    if row.author_id != me.id:
        raise refused(403, "messaging_refused", "Seul l'auteur change son message.")
    if row.deleted_at is not None or row.body is None:
        raise refused(409, "message_deleted", "Ce message est supprimé.")
    return row, seen


@router.post("/messages/{message_id}/edit", response_model=MessageOut)
def edit(
    request: Request, message_id: uuid.UUID, data: EditIn, session: Writer, db: DB
) -> MessageOut:
    at = now(request)
    box = cipher(request)
    me = service.person(db, session.user_id, at)
    row, seen = _own_message(db, me, message_id, at)
    seen = writable(db, me, seen, at)
    at = now(request)
    if row.forwarded_from is not None:
        # Sinon, on ferait dire à l'auteur d'origine ce qu'il n'a pas écrit.
        raise refused(409, "message_forwarded", "Un message transféré ne se modifie pas.")
    if db.get(Poll, row.id) is not None:
        # Les réponses données ne doivent pas changer de sens.
        raise refused(409, "poll_not_editable", "La question d'un sondage ne se modifie pas.")
    body = clean_text(data.body)
    if not body:
        raise refused(422, "message_empty", "Écrivez un message, ou supprimez-le.")
    before = body_of(box, row) or ""
    title_before = title_of(box, row) or ""
    title = title_before if data.title is None else data.title
    if title and title != title_before:
        check(policy.may_have_title(seen.rule, reply=row.thread_id is not None))
    if (body, title) != (before, title_before):
        check(service.may_call(me, seen, body, before))
        db.add(MessageVersion(message_id=row.id, body=row.body, title=row.title, replaced_at=at))
        row.body = box.encrypt(body.encode(), row.id)
        row.title = seal_title(box, title, row.id)
        row.edited_at = at
        delivery.mention(db, seen, row, body, at)
        service.announce(db, "changed", seen.row.id, by=me.id, message=str(row.id))
        db.flush()
    return messages_out(request, db, session, [row], seen.hidden_until)[0]


@router.post("/messages/{message_id}/delete", response_model=Done)
def delete(request: Request, message_id: uuid.UUID, session: Writer, db: DB) -> Done:
    """Caché tout de suite ; contenu effacé après 30 jours par le rôle de purge."""
    at = now(request)
    me = service.person(db, session.user_id, at)
    act_limit.hit(str(me.id))
    row, seen = _own_message(db, me, message_id, at)
    row.deleted_at = at
    row.pinned_at = row.pinned_by = None
    service.announce(db, "changed", seen.row.id, by=me.id, message=str(row.id))
    return Done()


@router.post("/messages/{message_id}/reaction", response_model=Done)
def react(
    request: Request, message_id: uuid.UUID, data: ReactionIn, session: Writer, db: DB
) -> Done:
    at = now(request)
    me = service.person(db, session.user_id, at)
    row, seen = message(db, me, message_id)
    seen = writable(db, me, seen, at)
    if row.deleted_at is not None:
        raise refused(409, "message_deleted", "Ce message est supprimé.")
    db.execute(
        insert(Reaction)
        .values(
            message_id=row.id,
            user_id=me.id,
            reaction=data.reaction,
            active=data.active,
            reacted_at=at,
        )
        .on_conflict_do_update(
            index_elements=[Reaction.message_id, Reaction.user_id, Reaction.reaction],
            set_={"active": data.active, "reacted_at": at},
            # La même réaction envoyée deux fois ne se signale qu'une.
            where=Reaction.active.is_distinct_from(data.active),
        )
    )
    service.announce(db, "changed", seen.row.id, by=me.id, message=str(row.id))
    return Done()


@router.post("/messages/{message_id}/pin", response_model=Done)
def pin(request: Request, message_id: uuid.UUID, data: PinIn, session: Writer, db: DB) -> Done:
    at = now(request)
    me = service.person(db, session.user_id, at)
    row, seen = locked_message(db, me, message_id, at)
    check(policy.may_pin(me, seen.rule))
    seen = writable(db, me, seen, at)
    if row.deleted_at is not None:
        raise refused(409, "message_deleted", "Ce message est supprimé.")
    row.pinned_at = at if data.pinned else None
    row.pinned_by = me.id if data.pinned else None
    service.announce(db, "changed", seen.row.id, by=me.id, message=str(row.id))
    return Done()


# --- Fichiers ---


@router.post(
    "/attachments",
    response_model=AttachmentOut,
    status_code=201,
    dependencies=[Depends(upload_rate_limit)],
)
async def upload(request: Request, session: Writer, db: DB) -> AttachmentOut:
    """Contenu brut et `X-File-Name`, comme `POST /api/files` : mêmes contrôles (SPEC §4.7)."""
    from jini.company_settings.service import current

    box = cipher(request)
    settings: Settings = current(request, db)
    name, announced = clean_name(request.headers.get("x-file-name"))
    data = await read_upload(request, db, session.user_id, settings.file_max_mb * 1024 * 1024)
    # Dans un fil à part : ni le chiffrement, ni le stockage, ni la base ne figent le serveur.
    return await run_in_threadpool(_keep, request, session, db, box, name, announced, data)


def _keep(
    request: Request,
    session: CurrentSession,
    db: Session,
    box: Cipher,
    name: str,
    announced: FileKind,
    data: bytes,
) -> AttachmentOut:
    if not data:
        raise refused(422, "file_empty", "Fichier vide.")
    kind = detect(data)
    if kind is None:
        raise refused(415, "file_type_refused", "Formats admis : PDF, JPG, PNG, HEIC, DOCX, XLSX.")
    if kind is not announced:
        raise refused(415, "file_type_mismatch", "Le contenu ne correspond pas à l'extension.")
    at = now(request)
    identifier = uuid.uuid4()
    sealed, file_key = box.encrypt_file(data, identifier)
    key = f"messages/{at:%Y/%m}/{uuid.uuid4()}"
    _store(request).put(key, sealed, "application/octet-stream")
    row = Attachment(
        id=identifier,
        storage_key=key,
        file_key=file_key,
        name=box.encrypt(name.encode(), identifier),
        kind=kind.value,
        size_bytes=len(data),
        uploaded_by=session.user_id,
        uploaded_at=at,
    )
    db.add(row)
    db.flush()
    return _attachment_out(box, row)


@router.get("/attachments/{attachment_id}", response_class=VerifiedFileResponse)
def read_attachment(
    request: Request, attachment_id: uuid.UUID, session: Reader, db: DB
) -> VerifiedFileResponse:
    """L'appartenance à la conversation est vérifiée à chaque lecture : pas de lien à partager.
    L'ouverture d'un document est auditée (RG-19) ; l'aperçu d'une image ne l'est pas."""
    at = now(request)
    box = cipher(request)
    not_found = refused(404, "attachment_not_found", "Fichier introuvable.")
    row = db.get(Attachment, attachment_id)
    if row is None or row.file_key is None:
        raise not_found
    if row.message_id is None:
        if row.uploaded_by != session.user_id:
            raise not_found
    else:
        me = service.person(db, session.user_id, at)
        # Aussi un groupe quitté depuis peu, si le fichier date de son passage, et l'historique
        # partagé avec un groupe.
        found = (
            service.message_for(db, me, row.message_id)
            or service.former_message(db, me, row.message_id, at)
            or service.shared_message(db, me, row.message_id)
        )
        if (found is None or found[0].deleted_at is not None) and not handles(
            db, me.id, row.message_id, at
        ):
            raise not_found
    try:
        data = box.decrypt_file(_store(request).get(row.storage_key), row.file_key, row.id)
    except UnreadableContentError as exc:
        raise refused(409, "file_integrity_error", "Fichier indisponible.") from exc
    kind = FileKind(row.kind)
    image = kind in IMAGES
    if not image:
        record_event(
            db,
            category=Category.SECURITY,
            action="message_attachment.opened",
            actor_id=session.user_id,
            resource_type="message_attachment",
            resource_id=row.id,
            occurred_at=at,
            context=Context(
                ip_address=request.client.host if request.client else None,
                user_agent=request.headers.get("user-agent"),
            ),
        )
    name = reveal(box, row.name, row.id) or "fichier"
    return VerifiedFileResponse(
        content=data,
        media_type=MEDIA_TYPES[kind],
        headers={
            "content-disposition": f"{'inline' if image else 'attachment'}; "
            f"filename*=UTF-8''{quote(name)}"
        },
    )


# --- Recherche ---


@router.post("/search", response_model=SearchOut, dependencies=[Depends(search_limit)])
def search(request: Request, data: SearchIn, session: Writer, db: DB) -> SearchOut:
    """Déchiffre et parcourt les seules conversations de la personne, des plus récents aux plus
    anciens. Un POST : les mots cherchés ne vont ni dans l'adresse ni dans les journaux."""
    me = service.person(db, session.user_id, now(request))
    box = cipher(request)
    if data.conversation_id is not None:
        seen = [conversation(db, me, data.conversation_id)]
    else:
        seen = service.visible_conversations(db, me)
    hidden = {s.row.id: s.hidden_until for s in seen}
    known = names(db)
    wanted = _fold(data.query)
    hits: list[Hit] = []
    rows = db.execute(
        select(
            Message.id,
            Message.seq,
            Message.conversation_id,
            Message.thread_id,
            Message.author_id,
            Message.created_at,
            Message.body,
            Message.title,
        )
        .where(Message.conversation_id.in_(list(hidden)), Message.deleted_at.is_(None))
        .order_by(Message.seq.desc())
        .limit(SEARCHED + 1)
    ).all()
    for row in rows[:SEARCHED]:
        if row.seq <= hidden[row.conversation_id]:
            continue
        body = reveal(box, row.body, row.id)
        title = reveal_title(box, row.title, row.id)
        if not body and not title:
            continue
        shown = service.with_names(body or "", known, FORMER)
        position = _fold(shown).find(wanted)
        if position < 0 and (title is None or wanted not in _fold(title)):
            continue
        start = max(0, position - 40)
        excerpt = ("…" if start else "") + shown[start:]
        hits.append(
            Hit(
                conversation_id=row.conversation_id,
                message_id=row.id,
                thread_id=row.thread_id,
                author_id=row.author_id,
                title=title,
                excerpt=_excerpt(excerpt) or "",
                at=row.created_at,
            )
        )
        if len(hits) == FOUND:
            break
    return SearchOut(hits=hits, complete=len(rows) <= SEARCHED and len(hits) < FOUND)


# --- Réglages de chacun ---


@router.post("/preferences", response_model=Done)
def preferences(data: PreferencesIn, session: Writer, db: DB) -> Done:
    """Les siennes, sur tous ses appareils. « Vu » est réciproque : qui le désactive ne voit plus
    celui des autres."""
    changes = data.model_dump(exclude_none=True)
    if not changes:
        return Done()
    db.execute(
        insert(MessagingPreference)
        .values(user_id=session.user_id, **changes)
        .on_conflict_do_update(index_elements=[MessagingPreference.user_id], set_=changes)
    )
    return Done()


@router.post("/devices", response_model=DeviceOut)
def add_device(request: Request, data: DeviceIn, session: Writer, db: DB) -> DeviceOut:
    if push.public_key(request.app.state.settings) is None:
        raise refused(503, "push_unavailable", "Les notifications ne sont pas configurées.")
    try:
        device_key, secret = push.unb64(data.public_key), push.unb64(data.auth_secret)
    except ValueError:
        device_key, secret = b"", b""
    if not push.allowed_endpoint(data.endpoint) or not push.valid_device_keys(device_key, secret):
        raise refused(422, "device_refused", "Cet appareil n'est pas pris en charge.")
    if data.resume and not push.may_resume(db, data.endpoint):
        return DeviceOut(active=False)
    values = {
        "user_id": session.user_id,
        "public_key": device_key,
        "auth_secret": secret,
        "active": True,
        "kind": "web",
        "session_id": session.id,
        "updated_at": now(request),
    }
    db.execute(
        insert(PushSubscription)
        .values(endpoint=data.endpoint, **values)
        .on_conflict_do_update(index_elements=[PushSubscription.endpoint], set_=values)
    )
    push.keep_latest(db, session.user_id, now(request))
    return DeviceOut(active=True)


@router.post("/devices/silence", response_model=Done)
def silence_devices(request: Request, session: Writer, db: DB) -> Done:
    """Tous ses appareils d'un coup, dont celui qu'on n'a plus en main."""
    push.silence(db, session.user_id, now(request))
    return Done()


@router.post("/devices/remove", response_model=Done)
def remove_device(request: Request, data: DeviceRef, session: Writer, db: DB) -> Done:
    row = db.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == data.endpoint,
            PushSubscription.user_id == session.user_id,
        )
    )
    if row is not None:
        row.active = False
        row.updated_at = now(request)
    return Done()


# --- Flux ---


def _still_allowed(request: Request, session_id: uuid.UUID) -> bool:
    """La session et les droits, revérifiés pendant la connexion, sans prolonger la session."""
    settings: Settings = request.app.state.settings
    at = now(request)
    with Session(engine_for(settings, request.app.state)) as db:
        row = db.get(UserSession, session_id)
        if row is None or row.ended_at is not None or at >= row.expires_at:
            return False
        if at - row.last_seen_at > timedelta(minutes=settings.session_idle_minutes):
            return False
        user = db.get(User, row.user_id)
        if user is None or user.status != "active":
            return False
        granted = effective_permissions(
            roles_of(db, row.user_id, at), tuple(row.amr), row.passkey_count
        )
        return Permission.MESSAGING_USE in granted


@router.get("/stream", response_class=EventStreamResponse)
async def stream(request: Request, session: Reader) -> EventStreamResponse:
    center = hub(request)
    opened = await run_in_threadpool(center.open, session.user_id, asyncio.get_running_loop())
    if opened is None:
        raise HTTPException(status_code=429, detail="Trop de fenêtres ouvertes.")

    async def events() -> AsyncIterator[str]:
        try:
            yield "retry: 3000\n\n"
            checked = time.monotonic()
            while True:
                try:
                    event = await asyncio.wait_for(opened.events.get(), HEARTBEAT_SECONDS)
                except TimeoutError:
                    event = None
                # Selon l'heure, pas selon le silence : un flux actif ne survit pas à la session.
                if event is None or time.monotonic() - checked >= HEARTBEAT_SECONDS:
                    if not await run_in_threadpool(_still_allowed, request, session.id):
                        return
                    checked = time.monotonic()
                # Un vrai événement, pas un commentaire : la page sait ainsi que le direct vit.
                yield f"data: {ALIVE if event is None else event}\n\n"
        finally:
            center.close(opened)

    return EventStreamResponse(events(), headers={"x-accel-buffering": "no"})
