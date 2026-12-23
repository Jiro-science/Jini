"""Équipes, canaux et propriétaires (SPEC §6.L, ADR-0054, #209).

Menaces : gérer une équipe sans en être propriétaire, ou une équipe de pôle à la main
(`may_manage_team`) ; apprendre qu'un canal privé existe (même 404 qu'une conversation inconnue ;
seuls les propriétaires de l'équipe en lisent le nom, ici, jamais les messages : RG-43) ; y inviter
quelqu'un hors de l'équipe ; laisser une équipe sans propriétaire (deux départs simultanés : verrou
par équipe) ; nommer propriétaire une personne seulement associée ; écrire dans ce qui se ferme
(verrou de la conversation) ; logo piégé (JPEG réencodé par l'interface, type réel vérifié, sans
métadonnées, servi aux seuls membres).
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.dialects.postgresql import insert

from jini.audit.journal import Context
from jini.files.models import StoredFile
from jini.files.routes import read_stored
from jini.files.types import MEDIA_TYPES, FileKind
from jini.http.file_response import VerifiedFileResponse
from jini.identity.sessions import now
from jini.messaging import ownership, service
from jini.messaging.access import DB, Reader, Writer, act_limit, check, refused, settled
from jini.messaging.models import Conversation, Team, TeamMember
from jini.messaging.routes import ConversationRef, Done, Name, PersonIn
from jini.organisation.photos import light_photo
from jini.policies import messaging as policy

router = APIRouter(prefix="/messaging", tags=["messaging"])

Color = Literal["green", "amber", "blue", "purple", "orange", "teal", "navy"]
People = Annotated[list[uuid.UUID], Field(max_length=100)]


class TeamIn(BaseModel):
    name: Name
    people: People = []
    color: Color = "green"


class TeamSettingsIn(BaseModel):
    name: Name | None = None
    color: Color | None = None
    members_create: bool | None = None
    members_call: bool | None = None


class LogoIn(BaseModel):
    """Le fichier choisi, ou rien pour revenir à l'initiale."""

    file_id: uuid.UUID | None


class ChannelIn(BaseModel):
    name: Name
    private: bool = False
    # Canal privé : les personnes invitées, parmi les membres de l'équipe.
    people: People = []


class OwnerIn(BaseModel):
    person_id: uuid.UUID
    owner: bool


class ClosedIn(BaseModel):
    closed: bool


class ChannelLine(BaseModel):
    """Ce qu'un propriétaire voit d'un canal, même privé : rien de ses messages."""

    id: uuid.UUID
    name: str
    general: bool
    private: bool
    closed: bool
    members: int
    owners: list[uuid.UUID]


class ChannelList(BaseModel):
    channels: list[ChannelLine]


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _team(db: DB, me: policy.Person, team_id: uuid.UUID, *, alone: bool = False) -> policy.Team:
    """L'équipe, si la personne en est membre. `alone` : avant de la changer, droits relus sous
    son verrou."""
    act_limit.hit(str(me.id))
    if alone:
        ownership.hold_team(db, team_id)
    found = service.teams(db, {team_id}).get(team_id)
    if found is None or not policy.in_team(me, found[0]):
        raise refused(404, "team_not_found", "Équipe introuvable.")
    return found[0]


def _room(
    db: DB,
    me: policy.Person,
    at: datetime,
    model: type[Team] | type[Conversation],
    limit: int,
    *only: ColumnElement[bool],
) -> None:
    """Fermées comprises : fermer puis recréer ne contourne pas la limite. Une création à la fois
    par personne."""
    service.hold(db, me.id, alone=True)
    recent = db.scalar(
        select(func.count())
        .select_from(model)
        .where(model.created_by == me.id, model.created_at > at - policy.CREATION_WINDOW, *only)
    )
    check(policy.may_create_more(recent or 0, limit))


def _managed(db: DB, me: policy.Person, team_id: uuid.UUID) -> policy.Team:
    team = _team(db, me, team_id, alone=True)
    check(policy.may_manage_team(me, team))
    return team


# --- Équipe commune ---


@router.post("/teams", response_model=ConversationRef, status_code=201)
def create_team(request: Request, data: TeamIn, session: Writer, db: DB) -> ConversationRef:
    """Renvoie son canal « Général ». Le créateur en est propriétaire."""
    at = now(request)
    me = service.person(db, session.user_id, at)
    check(policy.may_create_team(me))
    act_limit.hit(str(me.id))
    _room(db, me, at, Team, policy.TEAMS_CREATED)
    team = Team(kind="shared", name=data.name, color=data.color, created_by=me.id, created_at=at)
    db.add(team)
    db.flush()
    others = set(data.people) - {me.id}
    for person in service.people(db, others, at).values():
        check(policy.may_join_team(person))
    for uid in [me.id, *sorted(others)]:
        db.add(
            TeamMember(
                team_id=team.id, user_id=uid, added_by=me.id, added_at=at, owner=uid == me.id
            )
        )
    row = Conversation(
        kind="channel",
        name=service.GENERAL,
        team_id=team.id,
        general=True,
        created_by=me.id,
        created_at=at,
    )
    db.add(row)
    db.flush()
    ownership.audit(db, "message_team.created", team.id, at, by=me.id, context=_context(request))
    service.announce(db, "conversation", row.id, by=me.id)
    return ConversationRef(id=row.id)


@router.post("/teams/{team_id}/settings", response_model=Done)
def change_team(
    request: Request, team_id: uuid.UUID, data: TeamSettingsIn, session: Writer, db: DB
) -> Done:
    me = service.person(db, session.user_id, now(request))
    _managed(db, me, team_id)
    row = db.get_one(Team, team_id)
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(row, field, value)
    db.flush()
    ownership.audit(
        db,
        "message_team.settings_changed",
        team_id,
        now(request),
        by=me.id,
        context=_context(request),
        members_create=row.members_create,
        members_call=row.members_call,
    )
    ownership.announce_team(db, team_id, me.id)
    return Done()


@router.post("/teams/{team_id}/logo", response_model=Done)
def set_logo(request: Request, team_id: uuid.UUID, data: LogoIn, session: Writer, db: DB) -> Done:
    me = service.person(db, session.user_id, now(request))
    _managed(db, me, team_id)
    if data.file_id is not None:
        light_photo(request, db, me.id, data.file_id)
    db.get_one(Team, team_id).logo_file_id = data.file_id
    db.flush()
    action = "message_team.logo_set" if data.file_id else "message_team.logo_removed"
    ownership.audit(db, action, team_id, now(request), by=me.id, context=_context(request))
    ownership.announce_team(db, team_id, me.id)
    return Done()


@router.get("/teams/{team_id}/logo", response_class=VerifiedFileResponse)
def logo(request: Request, team_id: uuid.UUID, session: Reader, db: DB) -> VerifiedFileResponse:
    """Aux membres seulement, vérifié à chaque lecture : pas de lien à partager."""
    me = service.person(db, session.user_id, now(request))
    found = service.teams(db, {team_id}).get(team_id)
    row = db.get(Team, team_id)
    if found is None or row is None or not policy.in_team(me, found[0]) or not row.logo_file_id:
        raise refused(404, "team_not_found", "Équipe introuvable.")
    data = read_stored(request, db.get_one(StoredFile, row.logo_file_id))
    return VerifiedFileResponse(content=data, media_type=MEDIA_TYPES[FileKind.JPEG])


@router.post("/teams/{team_id}/closed", response_model=Done)
def close_team(
    request: Request, team_id: uuid.UUID, data: ClosedIn, session: Writer, db: DB
) -> Done:
    """Fermer ou rouvrir : lecture seule, rien n'est effacé."""
    me = service.person(db, session.user_id, now(request))
    team = _managed(db, me, team_id)
    if team.closed == data.closed:
        return Done()
    # Un message en cours d'envoi part avant la fermeture, ou pas du tout.
    for conversation_id in db.scalars(
        select(Conversation.id).where(Conversation.team_id == team_id).order_by(Conversation.id)
    ).all():
        service.hold(db, conversation_id, alone=True)
    at = now(request)
    row = db.get_one(Team, team_id)
    row.closed_at, row.closed_by = (at, me.id) if data.closed else (None, None)
    db.flush()
    action = "message_team.closed" if data.closed else "message_team.reopened"
    ownership.audit(db, action, team_id, at, by=me.id, context=_context(request))
    ownership.announce_team(db, team_id, me.id)
    return Done()


# --- Membres et propriétaires ---


@router.post("/teams/{team_id}/members", response_model=Done)
def add_member(
    request: Request, team_id: uuid.UUID, data: PersonIn, session: Writer, db: DB
) -> Done:
    me = service.person(db, session.user_id, now(request))
    team = _managed(db, me, team_id)
    if team.closed:
        raise refused(409, "team_closed", "Rouvrez d'abord l'équipe.")
    at = now(request)
    check(policy.may_join_team(service.person(db, data.person_id, at)))
    added = db.scalar(
        insert(TeamMember)
        .values(team_id=team_id, user_id=data.person_id, added_by=me.id, added_at=at)
        .on_conflict_do_nothing()
        .returning(TeamMember.id)
    )
    if added is not None:
        ownership.audit(
            db,
            "message_team.member_added",
            team_id,
            at,
            by=me.id,
            context=_context(request),
            user_id=data.person_id,
        )
        ownership.announce_team(db, team_id, me.id)
    return Done()


@router.post("/teams/{team_id}/members/remove", response_model=Done)
def remove_member(
    request: Request, team_id: uuid.UUID, data: PersonIn, session: Writer, db: DB
) -> Done:
    """Quitter une équipe commune, ou en retirer quelqu'un : ses canaux privés aussi."""
    me = service.person(db, session.user_id, now(request))
    team = _team(db, me, team_id, alone=True)
    if team.kind != "shared" or data.person_id != me.id:
        check(policy.may_manage_team(me, team))
    at = now(request)
    able = ownership.able_owners(team.owners, service.people(db, team.owners, at))
    check(policy.may_step_down(data.person_id, able))
    row = db.scalar(
        select(TeamMember).where(
            TeamMember.team_id == team_id,
            TeamMember.user_id == data.person_id,
            TeamMember.removed_at.is_(None),
        )
    )
    if row is None:
        return Done()
    row.removed_at, row.owner = at, False
    db.flush()
    ownership.leave_private_channels(db, team_id, data.person_id, at)
    ownership.audit(
        db,
        "message_team.member_removed",
        team_id,
        at,
        by=me.id,
        context=_context(request),
        user_id=data.person_id,
    )
    ownership.announce_team(db, team_id, me.id, str(data.person_id))
    return Done()


@router.post("/teams/{team_id}/owners", response_model=Done)
def change_owner(
    request: Request, team_id: uuid.UUID, data: OwnerIn, session: Writer, db: DB
) -> Done:
    me = service.person(db, session.user_id, now(request))
    team = _managed(db, me, team_id)
    at = now(request)
    if data.person_id not in team.members:
        raise refused(404, "member_not_found", "Cette personne n'est pas dans l'équipe.")
    if data.owner:
        check(policy.may_be_owner(service.person(db, data.person_id, at)))
    else:
        able = ownership.able_owners(team.owners, service.people(db, team.owners, at))
        check(policy.may_step_down(data.person_id, able))
    if (data.person_id in team.owners) != data.owner:
        ownership.set_team_owner(db, team_id, data.person_id, owner=data.owner)
        ownership.audit(
            db,
            "message_team.owner_added" if data.owner else "message_team.owner_removed",
            team_id,
            at,
            by=me.id,
            context=_context(request),
            user_id=data.person_id,
        )
        ownership.announce_team(db, team_id, me.id)
    return Done()


# --- Canaux ---


@router.get("/teams/{team_id}/channels", response_model=ChannelList)
def channels(request: Request, team_id: uuid.UUID, session: Reader, db: DB) -> ChannelList:
    """Réglages de l'équipe : tous ses canaux, privés compris, pour ses seuls propriétaires."""
    at = now(request)
    me = service.person(db, session.user_id, at)
    team = _team(db, me, team_id)
    if not policy.owns_team(me, team):
        raise refused(403, "messaging_refused", "Les propriétaires gèrent l'équipe.")
    rows = db.scalars(
        select(Conversation)
        .where(Conversation.team_id == team_id)
        .order_by(Conversation.general.desc(), Conversation.name, Conversation.id)
    ).all()
    present = service.participants_of(db, [r.id for r in rows if r.kind == "private"])
    return ChannelList(
        channels=[
            ChannelLine(
                id=row.id,
                name=row.name or "",
                general=row.general,
                private=row.kind == "private",
                closed=row.closed_at is not None,
                members=len(service.readers(db, row.id, at)),
                owners=[uid for uid, p in present.get(row.id, {}).items() if p.owner],
            )
            for row in rows
        ]
    )


@router.post("/teams/{team_id}/channels", response_model=ConversationRef, status_code=201)
def create_channel(
    request: Request, team_id: uuid.UUID, data: ChannelIn, session: Writer, db: DB
) -> ConversationRef:
    me = service.person(db, session.user_id, now(request))
    team = _team(db, me, team_id, alone=True)
    check(policy.may_create_channel(me, team, private=data.private))
    at = now(request)
    _room(
        db,
        me,
        at,
        Conversation,
        policy.CHANNELS_CREATED,
        Conversation.team_id.is_not(None),
        ~Conversation.general,
    )
    row = Conversation(
        kind="private" if data.private else "channel",
        name=data.name,
        team_id=team_id,
        created_by=me.id,
        created_at=at,
    )
    db.add(row)
    db.flush()
    if data.private:
        others = set(data.people) - {me.id}
        for person in service.people(db, others, at).values():
            _invited(person, team)
        for uid in [me.id, *sorted(others)]:
            service.add_participant(db, row.id, uid, by=me.id, at=at)
        ownership.set_channel_owner(db, row.id, me.id, owner=True)
        ownership.audit(
            db,
            "message_channel.private_created",
            row.id,
            at,
            by=me.id,
            kind="message_channel",
            context=_context(request),
        )
    service.announce(db, "conversation", row.id, by=me.id)
    return ConversationRef(id=row.id)


def _invited(person: policy.Person, team: policy.Team) -> None:
    if not policy.in_team(person, team):
        raise refused(403, "messaging_refused", "Un canal privé réunit des membres de l'équipe.")


@router.post("/conversations/{conversation_id}/closed", response_model=Done)
def close_channel(
    request: Request, conversation_id: uuid.UUID, data: ClosedIn, session: Writer, db: DB
) -> Done:
    """Fermer ou rouvrir un canal. Un propriétaire de l'équipe ferme aussi un canal privé dont il
    n'est pas membre."""
    me = service.person(db, session.user_id, now(request))
    act_limit.hit(str(me.id))
    service.hold(db, conversation_id, alone=True)
    row = service.fresh(db, conversation_id)
    unknown = refused(404, "conversation_not_found", "Conversation introuvable.")
    if row is None or row.team_id is None:
        raise unknown
    present = service.participants_of(db, [row.id]).get(row.id, {})
    rule = service.rule_of(row, present, service.teams(db, {row.team_id}))
    decision = policy.may_close_channel(me, rule)
    if (
        not decision.allowed
        and not policy.may_read(me, rule)
        and not (rule.team and policy.owns_team(me, rule.team))
    ):
        raise unknown
    check(decision)
    if (row.closed_at is not None) == data.closed:
        return Done()
    at = now(request)
    row.closed_at, row.closed_by = (at, me.id) if data.closed else (None, None)
    db.flush()
    ownership.audit(
        db,
        "message_channel.closed" if data.closed else "message_channel.reopened",
        row.id,
        at,
        by=me.id,
        kind="message_channel",
        context=_context(request),
    )
    if not data.closed:
        ownership.settle_channel(db, row.id, at)
    service.announce(db, "conversation", row.id, by=me.id)
    return Done()


@router.post("/conversations/{conversation_id}/owners", response_model=Done)
def change_channel_owner(
    request: Request, conversation_id: uuid.UUID, data: OwnerIn, session: Writer, db: DB
) -> Done:
    """Propriétaires d'un canal privé."""
    me = service.person(db, session.user_id, now(request))
    seen = settled(db, me, conversation_id)
    if seen.row.kind != "private":
        raise refused(404, "conversation_not_found", "Conversation introuvable.")
    check(policy.may_change_participants(me, seen.rule))
    if data.person_id not in seen.rule.participants:
        raise refused(404, "member_not_found", "Cette personne n'est pas dans le canal.")
    at = now(request)
    if data.owner:
        check(policy.may_be_owner(service.person(db, data.person_id, at)))
    else:
        able = ownership.able_owners(seen.rule.owners, service.people(db, seen.rule.owners, at))
        check(policy.may_step_down(data.person_id, able))
    if (data.person_id in seen.rule.owners) != data.owner:
        ownership.set_channel_owner(db, seen.row.id, data.person_id, owner=data.owner)
        ownership.audit(
            db,
            "message_channel.owner_added" if data.owner else "message_channel.owner_removed",
            seen.row.id,
            at,
            by=me.id,
            kind="message_channel",
            context=_context(request),
            user_id=data.person_id,
        )
        service.announce(db, "conversation", seen.row.id, by=me.id)
    return Done()
