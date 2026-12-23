"""Propriétaires des équipes communes et des canaux privés (ADR-0054, #209), et entrées et sorties
des équipes automatiques (ADR-0056, #231).

Un propriétaire qui perd l'accès à la messagerie ne laisse pas une équipe sans personne :
- **équipe commune** : le Président devient propriétaire ;
- **canal privé** : son plus ancien membre interne ; à défaut, le canal se ferme.

Fait dans la requête d'un départ, avant chaque message d'un canal privé, et par le worker, chaque
minute (`settle_all`) pour une fonction terminée ou un compte bloqué.

Menace : une personne sortie de l'équipe garde un canal privé. Son droit de lecture se perd tout de
suite (`policies.messaging.may_read`) ; ce passage date sa sortie avant le message suivant, qu'elle
ne relira donc pas pendant ses 30 jours.
"""

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Engine, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.messaging import service
from jini.messaging.models import Conversation, Participant, TeamMember
from jini.policies import messaging as policy

logger = logging.getLogger("jini.messaging")

People = Mapping[uuid.UUID, policy.Person]


def audit(
    db: Session,
    action: str,
    target: uuid.UUID,
    at: datetime,
    *,
    by: uuid.UUID | None = None,
    kind: str = "message_team",
    context: Context | None = None,
    rationale: str | None = None,
    **after: Any,
) -> None:
    """`by` vide : décidé par Jini. Que des identifiants, jamais le nom d'un canal."""
    record_event(
        db,
        category=Category.SECURITY,
        action=action,
        actor_id=by,
        resource_type=kind,
        resource_id=target,
        occurred_at=at,
        after=after or None,
        rationale=rationale,
        context=context,
    )


def able_owners(owners: frozenset[uuid.UUID], people: People) -> frozenset[uuid.UUID]:
    """Ceux qui peuvent encore agir : ni partis, ni bloqués, ni devenus simples associés."""
    return frozenset(uid for uid in owners if uid in people and people[uid].internal)


def hold_team(db: Session, team_id: uuid.UUID) -> None:
    """Un seul changement à la fois par équipe : deux propriétaires ne partent pas ensemble."""
    service.hold(db, team_id, alone=True)


# --- Équipe commune ---


@dataclass(frozen=True)
class TeamChange:
    demoted: frozenset[uuid.UUID]
    named: frozenset[uuid.UUID]


def _team_change(team: policy.Team, everyone: People) -> TeamChange | None:
    if team.kind != "shared":
        return None
    able = frozenset(
        uid for uid in able_owners(team.owners, everyone) if policy.in_team(everyone[uid], team)
    )
    # Encore dans la messagerie, mais sans fonction. Un compte bloqué garde sa place : il ne peut
    # rien, et la retrouve à son déblocage.
    demoted = frozenset(uid for uid in team.owners - able if uid in everyone)
    named = (
        frozenset()
        if able
        else (policy.next_owners(p for uid, p in everyone.items() if uid not in team.excluded))
    )
    return TeamChange(demoted, named) if demoted or named else None


@dataclass(frozen=True)
class Passage:
    entered: frozenset[uuid.UUID]
    gone: frozenset[uuid.UUID]


def _passage(team: policy.Team, everyone: People, placed: People) -> Passage | None:
    """Écart entre la règle et les entrées inscrites. L'accès, lui, a déjà suivi la règle. Un
    compte bloqué garde sa place, mais n'entre pas."""
    if team.rule is None:
        return None
    entered = frozenset(
        uid
        for uid, p in everyone.items()
        if uid not in team.members | team.recorded | team.excluded and policy.follows_rule(p, team)
    )
    gone = frozenset(
        uid
        for uid in team.recorded
        if uid not in placed or not policy.keeps_place(placed[uid], team)
    )
    return Passage(entered, gone) if entered or gone else None


def follow_rule(db: Session, team_id: uuid.UUID, at: datetime) -> None:
    """Inscrit les entrées et les sorties d'une équipe automatique, chacune au journal."""
    hold_team(db, team_id)
    known = service.teams(db, {team_id}).get(team_id)
    if known is None or known[0].rule is None:
        return
    team = known[0]
    placed = service.people(db, team.recorded, at, acting=False)
    change = _passage(team, service.everyone(db, at), placed)
    if change is None:
        return
    for uid in sorted(change.entered):
        db.execute(
            insert(TeamMember)
            .values(team_id=team_id, user_id=uid, added_by=uid, added_at=at, by_rule=True)
            .on_conflict_do_nothing()
        )
        audit(db, "message_team.member_entered", team_id, at, user_id=uid)
    for uid in sorted(change.gone):
        end_membership(db, team_id, uid, at)
        audit(db, "message_team.member_left", team_id, at, user_id=uid)
        announce_team(db, team_id, uid, str(uid))
    if change.entered:
        announce_team(db, team_id, min(change.entered))


def end_membership(db: Session, team_id: uuid.UUID, user_id: uuid.UUID, at: datetime) -> bool:
    """Date la sortie, de l'équipe et de ses canaux privés."""
    ended = db.scalar(
        update(TeamMember)
        .where(
            TeamMember.team_id == team_id,
            TeamMember.user_id == user_id,
            TeamMember.removed_at.is_(None),
        )
        .values(removed_at=at, owner=False)
        .returning(TeamMember.id)
    )
    leave_private_channels(db, team_id, user_id, at)
    return ended is not None


def settle_team(db: Session, team_id: uuid.UUID, at: datetime) -> None:
    follow_rule(db, team_id, at)
    hold_team(db, team_id)
    known = service.teams(db, {team_id}).get(team_id)
    change = _team_change(known[0], service.everyone(db, at)) if known else None
    if change is None:
        return
    for uid in sorted(change.demoted):
        set_team_owner(db, team_id, uid, owner=False)
        audit(db, "message_team.owner_removed", team_id, at, user_id=uid)
    for uid in sorted(change.named):
        db.execute(
            insert(TeamMember)
            .values(team_id=team_id, user_id=uid, added_by=uid, added_at=at)
            .on_conflict_do_nothing()
        )
        set_team_owner(db, team_id, uid, owner=True)
        audit(db, "message_team.owner_assigned", team_id, at, user_id=uid)
        announce_team(db, team_id, uid)


def set_team_owner(db: Session, team_id: uuid.UUID, user_id: uuid.UUID, *, owner: bool) -> None:
    db.execute(
        update(TeamMember)
        .where(
            TeamMember.team_id == team_id,
            TeamMember.user_id == user_id,
            TeamMember.removed_at.is_(None),
        )
        .values(owner=owner)
    )


def announce_team(db: Session, team_id: uuid.UUID, by: uuid.UUID, removed: str = "") -> None:
    general = db.scalar(
        select(Conversation.id).where(Conversation.team_id == team_id, Conversation.general)
    )
    if general is not None:
        extra = {"removed": removed} if removed else {}
        service.announce(db, "conversation", general, by=by, **extra)


# --- Canal privé ---


@dataclass(frozen=True)
class ChannelChange:
    gone: frozenset[uuid.UUID]
    demoted: frozenset[uuid.UUID]
    heir: uuid.UUID | None
    close: bool


def _channel_change(
    row: Conversation,
    present: Mapping[uuid.UUID, Participant],
    team: policy.Team,
    people: People,
    placed: People,
) -> ChannelChange | None:
    """`present` : du plus ancien au plus récent. `placed` : rôles en cours, compte bloqué ou non.
    Un compte bloqué garde sa place tant qu'il est de l'équipe. Sorti de l'équipe, il part tout de
    suite : daté à son retour, son départ lui ferait relire ce qui s'est dit en son absence."""
    here = [people[uid] for uid in present if uid in people]
    gone = frozenset(
        uid
        for uid in present
        if (uid in placed and not policy.keeps_place(placed[uid], team))
        or (uid in people and people[uid].member and not policy.in_team(people[uid], team))
    )
    kept = [p for p in here if p.member and p.id not in gone]
    owners = {p.id for p in kept if present[p.id].owner}
    able = {p.id for p in kept if p.internal} & owners
    heir = None if able else policy.channel_heir(kept)
    close = not able and heir is None and row.closed_at is None
    if not gone and not owners - able and heir is None and not close:
        return None
    return ChannelChange(gone, frozenset(owners - able), heir, close)


def settle_channel(db: Session, conversation_id: uuid.UUID, at: datetime) -> None:
    service.hold(db, conversation_id, alone=True)
    row = service.fresh(db, conversation_id)
    if row is None or row.kind != "private" or row.team_id is None:
        return
    present = service.participants_of(db, [row.id]).get(row.id, {})
    team = service.teams(db, {row.team_id})[row.team_id][0]
    people = service.people(db, set(present), at)
    placed = service.people(db, set(present), at, acting=False)
    change = _channel_change(row, present, team, people, placed)
    if change is None:
        return
    for uid in sorted(change.gone):
        service.remove_participant(db, row.id, uid, at)
        audit(db, "message_channel.member_removed", row.id, at, kind="message_channel", user_id=uid)
        service.announce(db, "conversation", row.id, by=uid, removed=str(uid))
    for uid in sorted(change.demoted):
        set_channel_owner(db, row.id, uid, owner=False)
        audit(db, "message_channel.owner_removed", row.id, at, kind="message_channel", user_id=uid)
    if change.heir is not None:
        set_channel_owner(db, row.id, change.heir, owner=True)
        audit(
            db,
            "message_channel.owner_assigned",
            row.id,
            at,
            kind="message_channel",
            user_id=change.heir,
        )
        service.announce(db, "conversation", row.id, by=change.heir)
    if change.close:
        row.closed_at = at
        db.flush()
        audit(db, "message_channel.closed", row.id, at, kind="message_channel")


def set_channel_owner(
    db: Session, conversation_id: uuid.UUID, user_id: uuid.UUID, *, owner: bool
) -> None:
    db.execute(
        update(Participant)
        .where(
            Participant.conversation_id == conversation_id,
            Participant.user_id == user_id,
            Participant.left_at.is_(None),
        )
        .values(owner=owner)
    )


def leave_private_channels(
    db: Session, team_id: uuid.UUID, user_id: uuid.UUID, at: datetime
) -> None:
    """Sortie de l'équipe : ses canaux privés aussi, avec les 30 jours de relecture."""
    for conversation_id in db.scalars(
        select(Conversation.id)
        .join(Participant, Participant.conversation_id == Conversation.id)
        .where(
            Conversation.team_id == team_id,
            Conversation.kind == "private",
            Participant.user_id == user_id,
            Participant.left_at.is_(None),
        )
        .order_by(Conversation.id)
    ).all():
        settle_channel(db, conversation_id, at)


def before_writing(db: Session, conversation_id: uuid.UUID, at: datetime) -> None:
    """À prendre avant d'écrire : répond après les arrivées et les départs en cours."""
    kind = db.scalar(select(Conversation.kind).where(Conversation.id == conversation_id))
    if kind == "private":
        settle_channel(db, conversation_id, at)
    else:
        service.hold(db, conversation_id)


# --- Worker ---


def settle_all(engine: Engine, at: datetime) -> None:
    """Ce qui a changé sans passer par la messagerie. Un seul examen, puis une transaction, sous
    verrou, pour chaque équipe ou canal à reprendre."""
    with Session(engine) as db:
        known, everyone = service.teams(db), service.everyone(db, at)
        recorded = {uid for team, _ in known.values() for uid in team.recorded}
        ruled = service.people(db, recorded, at, acting=False)
        teams = [
            tid
            for tid, (team, _) in known.items()
            if _team_change(team, everyone) or _passage(team, everyone, ruled)
        ]
        rows = db.scalars(select(Conversation).where(Conversation.kind == "private")).all()
        present = service.participants_of(db, [r.id for r in rows])
        inside = {uid for found in present.values() for uid in found}
        placed = service.people(db, inside, at, acting=False)
        channels = [
            r.id
            for r in rows
            if r.team_id
            and _channel_change(r, present.get(r.id, {}), known[r.team_id][0], everyone, placed)
        ]
    for settle, ids in ((settle_team, teams), (settle_channel, channels)):
        for identifier in ids:
            try:
                with Session(engine) as db, db.begin():
                    settle(db, identifier, at)
            except Exception:
                logger.exception("Propriétaire non désigné : %s", identifier)
