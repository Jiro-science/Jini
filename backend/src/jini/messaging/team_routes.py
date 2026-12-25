"""Équipes, canaux et propriétaires (SPEC §6.L, ADR-0054, #209), équipes automatiques (ADR-0056,
#231).

Menaces : gérer une équipe sans en être propriétaire, ou une équipe de pôle à la main
(`may_manage_team`) ; apprendre qu'un canal privé existe (même 404 qu'une conversation inconnue ;
seuls les propriétaires de l'équipe en lisent le nom, ici, jamais les messages : RG-43) ; y inviter
quelqu'un hors de l'équipe ; laisser une équipe sans propriétaire (deux départs simultanés : verrou
par équipe) ; nommer propriétaire une personne seulement associée ; écrire dans ce qui se ferme
(verrou de la conversation) ; logo piégé (JPEG réencodé par l'interface, type réel vérifié, sans
métadonnées, servi aux seuls membres) ; ouvrir une équipe à toute l'entreprise sans être de la
direction (`may_change_rule`, sur l'ancienne règle et la nouvelle) ; exclure ou réintégrer sans
droit, ou faire rentrer un exclu par un ajout à la main (`may_exclude`, `may_join_team`).
"""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Request
from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.dialects.postgresql import insert

from jini.audit.journal import Context
from jini.company_settings.service import current
from jini.files.models import StoredFile
from jini.files.routes import read_stored
from jini.files.types import MEDIA_TYPES, FileKind
from jini.http.file_response import VerifiedFileResponse
from jini.identity.sessions import now
from jini.messaging import ownership, service
from jini.messaging.access import DB, Reader, Writer, act_limit, check, refused, settled
from jini.messaging.models import Conversation, Team, TeamExclusion, TeamMember
from jini.messaging.routes import ConversationRef, Done, Name, PersonIn, clean_text
from jini.organisation.models import Department
from jini.organisation.photos import light_photo
from jini.policies import messaging as policy

router = APIRouter(prefix="/messaging", tags=["messaging"])

Color = Literal["green", "amber", "blue", "purple", "orange", "teal", "navy"]
People = Annotated[list[uuid.UUID], Field(max_length=100)]


class RuleIn(BaseModel):
    """Qui entre seul dans l'équipe. `departments` : seulement pour la règle des pôles."""

    kind: Literal["everyone", "employees", "shareholders", "departments"]
    departments: Annotated[list[uuid.UUID], Field(max_length=50)] = []


class TeamIn(BaseModel):
    name: Name
    people: People = []
    color: Color = "green"
    # Vide : équipe manuelle.
    rule: RuleIn | None = None


class TeamRuleIn(BaseModel):
    """Vide : l'équipe devient manuelle et garde ses membres."""

    rule: RuleIn | None


class ExclusionIn(BaseModel):
    person_id: uuid.UUID
    # Au journal d'audit ; l'interface rappelle de n'y mettre aucune donnée inutile.
    reason: Annotated[
        str,
        StringConstraints(max_length=500),
        AfterValidator(clean_text),
        StringConstraints(strip_whitespace=True, min_length=3),
    ]


class ExclusionLine(BaseModel):
    person_id: uuid.UUID
    excluded_by: uuid.UUID
    excluded_at: datetime


class ExclusionList(BaseModel):
    exclusions: list[ExclusionLine]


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


def _rule(db: DB, data: RuleIn | None) -> tuple[str | None, list[uuid.UUID]]:
    if data is None:
        return None, []
    departments = sorted(set(data.departments))
    known = select(func.count()).where(Department.id.in_(departments), Department.active)
    if departments and db.scalar(known) != len(departments):
        raise refused(404, "department_not_found", "Pôle introuvable.")
    return data.kind, departments


def _audit_rule(
    request: Request,
    db: DB,
    team_id: uuid.UUID,
    at: datetime,
    by: uuid.UUID,
    rule: str | None,
    departments: list[uuid.UUID],
) -> None:
    after: dict[str, Any] = {f"department_{n}": d for n, d in enumerate(departments, 1)}
    if rule:
        after["rule"] = rule
    ownership.audit(
        db,
        "message_team.rule_set" if rule else "message_team.rule_removed",
        team_id,
        at,
        by=by,
        context=_context(request),
        **after,
    )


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
    rule, departments = _rule(db, data.rule)
    if rule is not None:
        check(policy.may_set_rule(me, rule, departments))
    row, team_id = open_team(request, db, me, at, data, owner=me.id, rule=(rule, departments))
    if rule is not None:
        _audit_rule(request, db, team_id, at, me.id, rule, departments)
        ownership.follow_rule(db, team_id, at)
    service.announce(db, "conversation", row, by=me.id)
    return ConversationRef(id=row)


def open_team(
    request: Request,
    db: DB,
    me: policy.Person,
    at: datetime,
    data: TeamIn,
    *,
    owner: uuid.UUID,
    rule: tuple[str | None, list[uuid.UUID]] = (None, []),
) -> tuple[uuid.UUID, uuid.UUID]:
    """L'équipe, ses membres et son canal « Général ». Renvoie le canal, puis l'équipe."""
    _room(db, me, at, Team, current(request, db).messaging_teams_created)
    team = Team(
        kind="shared",
        name=data.name,
        color=data.color,
        rule=rule[0],
        rule_departments=rule[1],
        created_by=me.id,
        created_at=at,
    )
    db.add(team)
    db.flush()
    others = set(data.people) - {owner}
    for person in service.people(db, others, at).values():
        check(policy.may_join_team(person))
    for uid in [owner, *sorted(others)]:
        db.add(
            TeamMember(
                team_id=team.id, user_id=uid, added_by=me.id, added_at=at, owner=uid == owner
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
    return row.id, team.id


@router.post("/teams/{team_id}/settings", response_model=Done)
def change_team(
    request: Request, team_id: uuid.UUID, data: TeamSettingsIn, session: Writer, db: DB
) -> Done:
    me = service.person(db, session.user_id, now(request))
    _managed(db, me, team_id)
    return set_team(request, db, me, team_id, data)


def set_team(
    request: Request, db: DB, me: policy.Person, team_id: uuid.UUID, data: TeamSettingsIn
) -> Done:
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
    return shut_team(request, db, me, _managed(db, me, team_id), team_id, closed=data.closed)


def shut_team(
    request: Request,
    db: DB,
    me: policy.Person,
    team: policy.Team,
    team_id: uuid.UUID,
    *,
    closed: bool,
) -> Done:
    if team.closed == closed:
        return Done()
    # Un message en cours d'envoi part avant la fermeture, ou pas du tout.
    for conversation_id in db.scalars(
        select(Conversation.id).where(Conversation.team_id == team_id).order_by(Conversation.id)
    ).all():
        service.hold(db, conversation_id, alone=True)
    at = now(request)
    row = db.get_one(Team, team_id)
    row.closed_at, row.closed_by = (at, me.id) if closed else (None, None)
    db.flush()
    action = "message_team.closed" if closed else "message_team.reopened"
    ownership.audit(db, action, team_id, at, by=me.id, context=_context(request))
    ownership.announce_team(db, team_id, me.id)
    return Done()


@router.post("/teams/{team_id}/rule", response_model=Done)
def change_rule(
    request: Request, team_id: uuid.UUID, data: TeamRuleIn, session: Writer, db: DB
) -> Done:
    """Manuelle ou automatique, ou une autre règle. Les personnes ajoutées à la main restent."""
    me = service.person(db, session.user_id, now(request))
    team = _team(db, me, team_id, alone=True)
    rule, departments = _rule(db, data.rule)
    check(policy.may_change_rule(me, team, rule, departments))
    if team.closed:
        raise refused(409, "team_closed", "Rouvrez d'abord l'équipe.")
    if team.rule == rule and team.departments == set(departments):
        return Done()
    at = now(request)
    # L'ancienne règle d'abord : devenue manuelle, l'équipe garde ses membres du moment.
    ownership.follow_rule(db, team_id, at)
    if rule is None:
        db.execute(
            update(TeamMember)
            .where(TeamMember.team_id == team_id, TeamMember.removed_at.is_(None))
            .values(by_rule=False)
        )
    row = db.get_one(Team, team_id)
    row.rule, row.rule_departments = rule, departments
    db.flush()
    _audit_rule(request, db, team_id, at, me.id, rule, departments)
    ownership.follow_rule(db, team_id, at)
    ownership.announce_team(db, team_id, me.id)
    return Done()


# --- Membres et propriétaires ---


@router.post("/teams/{team_id}/members", response_model=Done)
def add_member(
    request: Request, team_id: uuid.UUID, data: PersonIn, session: Writer, db: DB
) -> Done:
    me = service.person(db, session.user_id, now(request))
    enter(request, db, me, _managed(db, me, team_id), team_id, data)
    return Done()


def enter(
    request: Request,
    db: DB,
    me: policy.Person,
    team: policy.Team,
    team_id: uuid.UUID,
    data: PersonIn,
) -> bool:
    """Ajoute un membre ; faux s'il y était déjà."""
    if team.closed:
        raise refused(409, "team_closed", "Rouvrez d'abord l'équipe.")
    at = now(request)
    check(policy.may_join_team(service.person(db, data.person_id, at), team))
    ownership.follow_rule(db, team_id, at)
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
    return added is not None


@router.post("/teams/{team_id}/members/remove", response_model=Done)
def remove_member(
    request: Request, team_id: uuid.UUID, data: PersonIn, session: Writer, db: DB
) -> Done:
    """Quitter une équipe commune, ou en retirer quelqu'un : ses canaux privés aussi."""
    me = service.person(db, session.user_id, now(request))
    team = _team(db, me, team_id, alone=True)
    if team.kind != "shared" or data.person_id != me.id:
        check(policy.may_manage_team(me, team))
    return leave(request, db, me, team, team_id, data)


def leave(
    request: Request,
    db: DB,
    me: policy.Person,
    team: policy.Team,
    team_id: uuid.UUID,
    data: PersonIn,
) -> Done:
    at = now(request)
    leaving = service.people(db, [data.person_id], at, acting=False)[data.person_id]
    check(policy.may_be_removed(leaving, team))
    able = ownership.able_owners(team.owners, service.people(db, team.owners, at))
    check(policy.may_step_down(data.person_id, able))
    if not ownership.end_membership(db, team_id, data.person_id, at):
        return Done()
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
    return name_owner(request, db, me, _managed(db, me, team_id), team_id, data)


def name_owner(
    request: Request,
    db: DB,
    me: policy.Person,
    team: policy.Team,
    team_id: uuid.UUID,
    data: OwnerIn,
) -> Done:
    at = now(request)
    target = service.people(db, [data.person_id], at, acting=False)[data.person_id]
    if not policy.keeps_place(target, team):
        raise refused(404, "member_not_found", "Cette personne n'est pas dans l'équipe.")
    # Entrée par la règle à l'instant : son inscription porte le titre de propriétaire.
    ownership.follow_rule(db, team_id, at)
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


# --- Exclusion d'une équipe automatique, par la direction ---


@router.get("/teams/{team_id}/exclusions", response_model=ExclusionList)
def exclusions(request: Request, team_id: uuid.UUID, session: Reader, db: DB) -> ExclusionList:
    """Sans le « pourquoi », qui reste au journal d'audit."""
    me = service.person(db, session.user_id, now(request))
    check(policy.may_exclude(me, _team(db, me, team_id)))
    return ExclusionList(
        exclusions=[
            ExclusionLine(
                person_id=row.user_id, excluded_by=row.excluded_by, excluded_at=row.excluded_at
            )
            for row in db.scalars(
                select(TeamExclusion)
                .where(TeamExclusion.team_id == team_id, TeamExclusion.readmitted_at.is_(None))
                .order_by(TeamExclusion.excluded_at, TeamExclusion.id)
            )
        ]
    )


@router.post("/teams/{team_id}/exclusions", response_model=Done)
def exclude(
    request: Request, team_id: uuid.UUID, data: ExclusionIn, session: Writer, db: DB
) -> Done:
    """Cas exceptionnel : la personne sort tout de suite, canaux privés compris, et la règle ne la
    fait plus entrer."""
    me = service.person(db, session.user_id, now(request))
    team = _team(db, me, team_id, alone=True)
    check(policy.may_exclude(me, team))
    if data.person_id in team.excluded:
        return Done()
    at = now(request)
    target = service.people(db, [data.person_id], at, acting=False)[data.person_id]
    check(policy.may_be_excluded(target, me, team))
    able = ownership.able_owners(team.owners, service.people(db, team.owners, at))
    check(policy.may_step_down(data.person_id, able))
    db.add(
        TeamExclusion(team_id=team_id, user_id=data.person_id, excluded_by=me.id, excluded_at=at)
    )
    db.flush()
    ownership.end_membership(db, team_id, data.person_id, at)
    ownership.audit(
        db,
        "message_team.member_excluded",
        team_id,
        at,
        by=me.id,
        context=_context(request),
        rationale=data.reason,
        user_id=data.person_id,
    )
    ownership.announce_team(db, team_id, me.id, str(data.person_id))
    return Done()


@router.post("/teams/{team_id}/exclusions/lift", response_model=Done)
def readmit(request: Request, team_id: uuid.UUID, data: PersonIn, session: Writer, db: DB) -> Done:
    """Réintégrer : la règle la fait rentrer si elle correspond encore."""
    me = service.person(db, session.user_id, now(request))
    team = _team(db, me, team_id, alone=True)
    check(policy.may_exclude(me, team))
    if data.person_id not in team.excluded:
        return Done()
    at = now(request)
    db.execute(
        update(TeamExclusion)
        .where(
            TeamExclusion.team_id == team_id,
            TeamExclusion.user_id == data.person_id,
            TeamExclusion.readmitted_at.is_(None),
        )
        .values(readmitted_by=me.id, readmitted_at=at)
    )
    ownership.audit(
        db,
        "message_team.member_readmitted",
        team_id,
        at,
        by=me.id,
        context=_context(request),
        user_id=data.person_id,
    )
    ownership.follow_rule(db, team_id, at)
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
        current(request, db).messaging_channels_created,
        Conversation.team_id.is_not(None),
        ~Conversation.general,
    )
    _free_name(db, me, team_id, data.name)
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


def _free_name(db: DB, me: policy.Person, team_id: uuid.UUID, name: str) -> None:
    """Sous le verrou de l'équipe : deux créations simultanées se suivent."""
    rows = db.scalars(select(Conversation).where(Conversation.team_id == team_id)).all()
    present = service.participants_of(db, [r.id for r in rows])
    known = service.teams(db, {team_id})
    decision = policy.may_name_channel(
        me,
        name,
        [(r.name or "", service.rule_of(r, present.get(r.id, {}), known)) for r in rows],
    )
    if not decision.allowed:
        raise refused(409, "channel_name_taken", decision.reason or "Nom déjà pris.")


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
