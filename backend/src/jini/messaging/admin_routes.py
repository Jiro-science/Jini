"""Équipes communes manuelles, tenues par l'administrateur technique (SPEC §3.2 et §6.L, ADR-0062).

Il crée, renomme, ferme, ajoute et retire des membres, nomme des propriétaires, dans des équipes
dont il n'est pas membre. Les règles d'une équipe (dernier propriétaire, exclusions, limites)
restent celles de `team_routes`.

Menaces : lire par ce chemin (aucune route ne renvoie un message, un canal ni un nom de canal) ;
s'ouvrir une équipe (`may_administer_member` refuse qu'il s'ajoute ou se nomme) ; toucher une équipe
automatique, de pôle ou « Toute l'entreprise » (`may_administer_team`, avec la même réponse 404
qu'une équipe inconnue) ; y faire entrer un complice sans bruit (journal d'audit, et mail aux
propriétaires à chaque entrée ou nomination).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import select

from jini.capital.notify import notify
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.mail import JiniPath, NotificationTitle
from jini.messaging import ownership, service
from jini.messaging.access import DB, act_limit, check, refused
from jini.messaging.models import Team
from jini.messaging.routes import Done, Name, PersonIn
from jini.messaging.team_routes import (
    ClosedIn,
    OwnerIn,
    People,
    TeamIn,
    TeamSettingsIn,
    enter,
    leave,
    name_owner,
    open_team,
    set_team,
    shut_team,
)
from jini.organisation.models import PersonProfile
from jini.policies import messaging as policy

router = APIRouter(prefix="/messaging/administration", tags=["messaging"])
Reader = Annotated[CurrentSession, requires(Permission.TEAMS_ADMINISTER)]
Writer = Annotated[CurrentSession, requires(Permission.TEAMS_ADMINISTER, csrf=True)]


class TeamMemberLine(BaseModel):
    id: uuid.UUID
    owner: bool


class TeamLine(BaseModel):
    id: uuid.UUID
    name: str
    closed: bool
    members: list[TeamMemberLine]


class PersonLine(BaseModel):
    id: uuid.UUID
    name: str


class TeamList(BaseModel):
    teams: list[TeamLine]
    # Ceux qui peuvent entrer dans une équipe.
    people: list[PersonLine]


class NewTeamIn(BaseModel):
    name: Name
    # Une autre personne que lui : il ne crée pas ici une équipe pour lui-même.
    owner_id: uuid.UUID
    people: People = []


class NameIn(BaseModel):
    name: Name


def _held(
    request: Request, db: DB, session: CurrentSession, team_id: uuid.UUID
) -> tuple[policy.Person, policy.Team]:
    """L'équipe sous son verrou, si elle est de celles qu'il tient."""
    act_limit.hit(str(session.user_id))
    me = service.person(db, session.user_id, now(request))
    ownership.hold_team(db, team_id)
    found = service.teams(db, {team_id}).get(team_id)
    if found is None or not policy.may_administer_team(me, found[0]).allowed:
        raise refused(404, "team_not_found", "Équipe introuvable.")
    return me, found[0]


def _tell_owners(request: Request, db: DB, team: policy.Team) -> None:
    db.commit()
    notify(
        db,
        request.app.state.mail_sender,
        team.owners,
        NotificationTitle.TEAM_ADMINISTERED,
        path=JiniPath("/messagerie"),
    )


@router.get("/teams", response_model=TeamList)
def team_list(request: Request, session: Reader, db: DB) -> TeamList:
    at = now(request)
    me = service.person(db, session.user_id, at)
    known = {
        tid: team
        for tid, (team, _) in service.teams(db).items()
        if policy.may_administer_team(me, team).allowed
    }
    everyone = service.everyone(db, at)
    names = {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
        )
    }
    rows = db.scalars(select(Team).where(Team.id.in_(known)).order_by(Team.name, Team.id)).all()
    return TeamList(
        teams=[
            TeamLine(
                id=row.id,
                name=row.name or "",
                closed=row.closed_at is not None,
                members=[
                    TeamMemberLine(id=uid, owner=uid in known[row.id].owners)
                    for uid in sorted(known[row.id].members, key=lambda u: names.get(u, ""))
                ],
            )
            for row in rows
        ],
        people=[
            PersonLine(id=uid, name=names[uid])
            for uid in sorted(set(everyone) & set(names), key=lambda u: names[u])
        ],
    )


@router.post("/teams", response_model=Done, status_code=201)
def new_team(request: Request, data: NewTeamIn, session: Writer, db: DB) -> Done:
    at = now(request)
    act_limit.hit(str(session.user_id))
    me = service.person(db, session.user_id, at)
    for uid in {data.owner_id, *data.people}:
        check(policy.may_administer_member(me, uid))
    owner = service.person(db, data.owner_id, at)
    check(policy.may_be_owner(owner))
    team = TeamIn(name=data.name, people=data.people)
    row, _ = open_team(request, db, me, at, team, owner=owner.id)
    service.announce(db, "conversation", row, by=owner.id)
    return Done()


@router.post("/teams/{team_id}/name", response_model=Done)
def rename_team(
    request: Request, team_id: uuid.UUID, data: NameIn, session: Writer, db: DB
) -> Done:
    me, _ = _held(request, db, session, team_id)
    return set_team(request, db, me, team_id, TeamSettingsIn(name=data.name))


@router.post("/teams/{team_id}/closed", response_model=Done)
def close(request: Request, team_id: uuid.UUID, data: ClosedIn, session: Writer, db: DB) -> Done:
    me, team = _held(request, db, session, team_id)
    return shut_team(request, db, me, team, team_id, closed=data.closed)


@router.post("/teams/{team_id}/members", response_model=Done)
def add(request: Request, team_id: uuid.UUID, data: PersonIn, session: Writer, db: DB) -> Done:
    me, team = _held(request, db, session, team_id)
    check(policy.may_administer_member(me, data.person_id))
    if enter(request, db, me, team, team_id, data):
        _tell_owners(request, db, team)
    return Done()


@router.post("/teams/{team_id}/members/remove", response_model=Done)
def remove(request: Request, team_id: uuid.UUID, data: PersonIn, session: Writer, db: DB) -> Done:
    me, team = _held(request, db, session, team_id)
    return leave(request, db, me, team, team_id, data)


@router.post("/teams/{team_id}/owners", response_model=Done)
def owners(request: Request, team_id: uuid.UUID, data: OwnerIn, session: Writer, db: DB) -> Done:
    me, team = _held(request, db, session, team_id)
    if data.owner:
        check(policy.may_administer_member(me, data.person_id))
    done = name_owner(request, db, me, team, team_id, data)
    if data.owner and data.person_id not in team.owners:
        _tell_owners(request, db, team)
    return done
