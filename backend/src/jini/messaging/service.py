"""Messagerie : personnes, équipes, conversations visibles et envoi d'un message.

Toute lecture part de `conversation_for` ou de `visible_conversations` : l'appartenance est
vérifiée à chaque requête (RG-39), jamais déduite d'un identifiant reçu.
"""

import json
import re
import uuid
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from jini.db import reading
from jini.identity.models import FunctionAssignment, User
from jini.identity.permissions import Permission, Roles, permissions_for, roles_of_many
from jini.identity.roles import Capacity, Function
from jini.messaging.models import (
    Conversation,
    ConversationState,
    Message,
    MessageVersion,
    MessagingPreference,
    Participant,
    Team,
    TeamExclusion,
    TeamMember,
)
from jini.organisation.models import Department, PersonProfile
from jini.policies import messaging as policy
from jini.policies.common import PolicyDecision, allow

CHANNEL = "jini_messaging"
GENERAL = "Général"
NAME_LENGTH = 80
# Mention dans le texte : @{identifiant}. L'interface affiche le nom.
MENTION = re.compile(r"@\{([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})\}")
# Mention de tous : @{all}, @{channel}, @{team}.
CALL = re.compile(r"@\{(all|channel|team)\}")
CALL_NAMES = {"all": "tous", "channel": "canal", "team": "équipe"}


# --- Personnes ---


def person(db: Session, user_id: uuid.UUID, at: datetime) -> policy.Person:
    return people(db, [user_id], at)[user_id]


def people(
    db: Session, ids: Collection[uuid.UUID], at: datetime, *, acting: bool = True
) -> dict[uuid.UUID, policy.Person]:
    """Rôles et pôles en cours, en un nombre fixe de requêtes. Sans rôle, donc hors de la
    messagerie : un compte inactif, ou une personne dont aucun rôle n'ouvre plus la messagerie
    (droit retiré par une décision) ; ni notification, ni envoi prévu ne lui échappent.
    `acting=False` : rôles en cours sans ces deux filtres, seulement pour savoir qui est encore
    d'une équipe (`policy.keeps_place`), jamais pour donner un accès."""
    # Un rôle qui n'ouvre pas la messagerie n'y donne rien, même si un autre rôle l'ouvre : un
    # employé privé du droit, aussi associé extérieur, n'y est plus qu'associé extérieur.
    known = select(User.id).where(User.id.in_(ids))
    counted = set(db.scalars(known.where(User.status == "active") if acting else known))
    roles = {
        uid: _opening(held) if acting else held
        for uid, held in roles_of_many(db, counted, at).items()
    }
    departments: dict[uuid.UUID, set[uuid.UUID]] = {}
    heads: dict[uuid.UUID, set[uuid.UUID]] = {}
    for uid, function, department in db.execute(
        select(
            FunctionAssignment.user_id,
            FunctionAssignment.function,
            FunctionAssignment.department_id,
        ).where(
            FunctionAssignment.user_id.in_(roles),
            FunctionAssignment.department_id.is_not(None),
            FunctionAssignment.started_at <= at,
            or_(FunctionAssignment.ended_at.is_(None), FunctionAssignment.ended_at > at),
        )
    ):
        # Fonction d'une initialisation pas encore confirmée : sans effet (ADR-0022).
        if department is None or function not in {f.value for f in roles[uid].functions}:
            continue
        departments.setdefault(uid, set()).add(department)
        if function == Function.DEPARTMENT_HEAD.value:
            heads.setdefault(uid, set()).add(department)
    return {
        uid: policy.Person(
            id=uid,
            roles=frozenset(
                {
                    *(f.value for f in roles[uid].functions),
                    *(c.value for c in roles[uid].capacities),
                }
            )
            if uid in roles
            else frozenset(),
            departments=frozenset(departments.get(uid, ())),
            heads=frozenset(heads.get(uid, ())),
        )
        for uid in ids
    }


def _opening(held: Roles) -> Roles:
    """Les seuls rôles qui ouvrent eux-mêmes la messagerie, droits réglés par décision compris."""

    none: frozenset[Any] = frozenset()

    def opens(function: Function | None = None, capacity: Capacity | None = None) -> bool:
        alone = replace(
            held,
            functions=frozenset({function}) if function else none,
            capacities=frozenset({capacity}) if capacity else none,
        )
        return Permission.MESSAGING_USE in permissions_for(alone)

    return replace(
        held,
        functions=frozenset(f for f in held.functions if opens(function=f)),
        capacities=frozenset(c for c in held.capacities if opens(capacity=c)),
    )


def everyone(db: Session, at: datetime) -> dict[uuid.UUID, policy.Person]:
    """Toutes les personnes qui ont accès à la messagerie (moins de 100, SPEC §1.3)."""
    ids = db.scalars(select(User.id).where(User.status == "active")).all()
    return {uid: p for uid, p in people(db, ids, at).items() if p.member}


# --- Équipes et conversations ---


def ensure_teams(db: Session, at: datetime) -> None:
    """L'équipe de l'entreprise et celle de chaque pôle, avec leur canal « Général » : créées à
    la première visite, puis à chaque nouveau pôle."""
    known: set[uuid.UUID | None] = set()
    company = None
    for team_id, kind, department in db.execute(
        select(Team.id, Team.kind, Team.department_id).where(
            Team.kind.in_(("company", "department"))
        )
    ):
        if kind == "company":
            company = team_id
        else:
            known.add(department)
    missing = [d for d in db.scalars(select(Department.id)) if d not in known]
    if company is not None and not missing:
        return
    values = [{"kind": "department", "department_id": d, "created_at": at} for d in missing]
    if company is None:
        values.append({"kind": "company", "department_id": None, "created_at": at})
    db.execute(insert(Team).values(values).on_conflict_do_nothing())
    without = db.scalars(
        select(Team.id).where(
            Team.id.not_in(select(Conversation.team_id).where(Conversation.general)),
        )
    ).all()
    if without:
        db.execute(
            insert(Conversation)
            .values(
                [
                    {
                        "kind": "channel",
                        "name": GENERAL,
                        "team_id": team,
                        "general": True,
                        "created_at": at,
                    }
                    for team in without
                ]
            )
            .on_conflict_do_nothing()
        )


def teams(
    db: Session, ids: Collection[uuid.UUID] | None = None
) -> dict[uuid.UUID, tuple[policy.Team, str]]:
    """Chaque équipe vue par la règle, et son nom affiché. `ids` : celles-là seulement."""
    if ids is not None and not ids:
        return {}
    departments = {d.id: d for d in db.scalars(select(Department))}
    members: dict[uuid.UUID, set[uuid.UUID]] = {}
    owners: dict[uuid.UUID, set[uuid.UUID]] = {}
    recorded: dict[uuid.UUID, set[uuid.UUID]] = {}
    excluded: dict[uuid.UUID, set[uuid.UUID]] = {}
    for team_id, user_id in db.execute(
        select(TeamExclusion.team_id, TeamExclusion.user_id).where(
            TeamExclusion.readmitted_at.is_(None),
            *([] if ids is None else [TeamExclusion.team_id.in_(ids)]),
        )
    ):
        excluded.setdefault(team_id, set()).add(user_id)
    for team_id, user_id, owner, by_rule in db.execute(
        select(TeamMember.team_id, TeamMember.user_id, TeamMember.owner, TeamMember.by_rule).where(
            TeamMember.removed_at.is_(None),
            *([] if ids is None else [TeamMember.team_id.in_(ids)]),
        )
    ):
        (recorded if by_rule else members).setdefault(team_id, set()).add(user_id)
        if owner:
            owners.setdefault(team_id, set()).add(user_id)
    found = {}
    # Relu en base à chaque appel : une fermeture décidée pendant une attente compte.
    wanted = select(Team) if ids is None else select(Team).where(Team.id.in_(ids))
    for row in db.scalars(wanted.execution_options(populate_existing=True)):
        department = departments.get(row.department_id) if row.department_id else None
        name = row.name or (department.name if department else "Toute l'entreprise")
        found[row.id] = (
            policy.Team(
                kind=row.kind,
                department=row.department_id,
                active=department.active if department else True,
                members=frozenset(members.get(row.id, set())),
                owners=frozenset(owners.get(row.id, set())),
                closed=row.closed_at is not None,
                members_create=row.members_create,
                members_call=row.members_call,
                rule=row.rule,
                departments=frozenset(row.rule_departments),
                recorded=frozenset(recorded.get(row.id, set())),
                excluded=frozenset(excluded.get(row.id, set())),
            ),
            name,
        )
    return found


def teams_of(db: Session, me: policy.Person) -> dict[uuid.UUID, tuple[policy.Team, str]]:
    """Celles qui peuvent concerner la personne : le coût ne dépend pas des équipes des autres."""
    return dict(reading.once(db, ("teams", me.id), lambda: _teams_of(db, me)))


def _teams_of(db: Session, me: policy.Person) -> dict[uuid.UUID, tuple[policy.Team, str]]:
    mine = select(TeamMember.team_id).where(
        TeamMember.user_id == me.id, TeamMember.removed_at.is_(None)
    )
    ids = db.scalars(
        select(Team.id).where(or_(Team.kind != "shared", Team.rule.is_not(None), Team.id.in_(mine)))
    ).all()
    return teams(db, ids)


@dataclass(frozen=True)
class Seen:
    """Une conversation que la personne peut lire."""

    row: Conversation
    rule: policy.Conversation
    # Messages jusqu'à ce numéro : cachés (historique non partagé).
    hidden_until: int = 0


def participants_of(
    db: Session, ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, dict[uuid.UUID, Participant]]:
    found: dict[uuid.UUID, dict[uuid.UUID, Participant]] = {}
    for row in db.scalars(
        select(Participant)
        .where(Participant.conversation_id.in_(list(ids)), Participant.left_at.is_(None))
        .order_by(Participant.joined_at, Participant.id)
        .execution_options(populate_existing=True)
    ):
        found.setdefault(row.conversation_id, {})[row.user_id] = row
    return found


def rule_of(
    row: Conversation,
    present: Mapping[uuid.UUID, Participant],
    known_teams: Mapping[uuid.UUID, tuple[policy.Team, str]],
) -> policy.Conversation:
    return policy.Conversation(
        kind=row.kind,
        participants=frozenset(present),
        team=known_teams[row.team_id][0] if row.team_id else None,
        owners=frozenset(uid for uid, p in present.items() if p.owner),
        general=row.general,
        closed=row.closed_at is not None,
    )


def _seen(
    me: policy.Person,
    row: Conversation,
    present: dict[uuid.UUID, Participant],
    known_teams: dict[uuid.UUID, tuple[policy.Team, str]],
) -> Seen | None:
    rule = rule_of(row, present, known_teams)
    if not policy.may_read(me, rule):
        return None
    mine = present.get(me.id)
    return Seen(row, rule, mine.hidden_until if mine else 0)


def visible_conversations(db: Session, me: policy.Person) -> list[Seen]:
    if not me.member:
        return []
    known = teams_of(db, me)
    mine = select(Participant.conversation_id).where(
        Participant.user_id == me.id, Participant.left_at.is_(None)
    )
    open_teams = [tid for tid, (team, _) in known.items() if policy.in_team(me, team)]
    rows = db.scalars(
        select(Conversation).where(
            or_(
                Conversation.id.in_(mine),
                and_(Conversation.kind == "channel", Conversation.team_id.in_(open_teams)),
            )
        )
    ).all()
    # Canal privé d'une équipe quittée, dont la sortie n'est pas encore datée.
    known |= teams(db, {r.team_id for r in rows if r.team_id} - set(known))
    present = participants_of(db, [r.id for r in rows if r.kind != "channel"])
    found = [_seen(me, r, present.get(r.id, {}), known) for r in rows]
    return [s for s in found if s is not None]


def fresh(db: Session, conversation_id: uuid.UUID) -> Conversation | None:
    """Relue en base : une fermeture décidée pendant une attente compte."""
    return db.scalar(
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .execution_options(populate_existing=True)
    )


def conversation_for(db: Session, me: policy.Person, conversation_id: uuid.UUID) -> Seen | None:
    row = fresh(db, conversation_id)
    if row is None:
        return None
    known = teams(db, {row.team_id} if row.team_id else set())
    return _seen(me, row, participants_of(db, [row.id]).get(row.id, {}), known)


def message_for(
    db: Session, me: policy.Person, message_id: uuid.UUID, *, lock: bool = False
) -> tuple[Message, Seen] | None:
    """Un message que la personne peut voir, y compris supprimé (son texte reste caché)."""
    row = db.get(Message, message_id, with_for_update=lock or None, populate_existing=lock)
    if row is None:
        return None
    seen = conversation_for(db, me, row.conversation_id)
    if seen is None or row.seq <= seen.hidden_until:
        return None
    return row, seen


def former_passages(db: Session, me: policy.Person, at: datetime) -> list[Participant]:
    """Groupes quittés depuis 30 jours au plus, de son fait ou non."""
    if not me.member:
        return []
    return list(reading.once(db, ("passages", me.id), lambda: _former_passages(db, me, at), at))


def _former_passages(db: Session, me: policy.Person, at: datetime) -> list[Participant]:
    return list(
        db.scalars(
            select(Participant)
            .where(
                Participant.user_id == me.id,
                Participant.left_at > at - policy.FORMER_ACCESS,
                Participant.joined_seq.is_not(None),
                Participant.left_seq.is_not(None),
            )
            .order_by(Participant.left_at.desc())
        )
    )


def former_message(
    db: Session, me: policy.Person, message_id: uuid.UUID, at: datetime, *, lock: bool = False
) -> tuple[Message, Participant] | None:
    """Un message d'un groupe quitté, s'il date du temps où la personne y était. Il se lit et se
    signale ; aucune autre route ne le connaît."""
    row = db.get(Message, message_id, with_for_update=lock or None, populate_existing=lock)
    if row is None:
        return None
    for passage in former_passages(db, me, at):
        if passage.conversation_id == row.conversation_id and (
            (passage.joined_seq or 0) < row.seq <= (passage.left_seq or 0)
        ):
            return row, passage
    return None


def shared_message(
    db: Session, me: policy.Person, message_id: uuid.UUID
) -> tuple[Message, Conversation] | None:
    """Un message d'une conversation à deux, lu par le groupe avec qui son historique est partagé.
    Seules les pièces jointes passent par ici : on n'y répond pas."""
    row = db.get(Message, message_id)
    if row is None:
        return None
    for group in db.scalars(
        select(Conversation).where(
            Conversation.shared_from == row.conversation_id, Conversation.shared_until >= row.seq
        )
    ):
        seen = conversation_for(db, me, group.id)
        if seen and policy.may_read_shared(me, seen.rule, hidden_until=seen.hidden_until):
            return row, group
    return None


def given_names(db: Session, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    return {
        uid: name
        for uid, name in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name).where(
                PersonProfile.user_id.in_(ids)
            )
        )
    }


def group_title(
    row: Conversation, present: Collection[uuid.UUID], me: uuid.UUID, given: Mapping[uuid.UUID, str]
) -> str:
    """Nom d'un groupe pour cette personne : le sien, sinon les prénoms des autres."""
    if row.name:
        return row.name
    return policy.group_label(sorted(given[uid] for uid in present if uid != me and uid in given))


def texts_at(
    db: Session, ids: Collection[uuid.UUID], at: datetime
) -> dict[uuid.UUID, MessageVersion]:
    """Texte et titre, à cet instant, des messages corrigés depuis : la plus ancienne version
    remplacée ensuite. Un message absent du résultat n'a pas changé."""
    found: dict[uuid.UUID, MessageVersion] = {}
    for version in db.scalars(
        select(MessageVersion)
        .where(MessageVersion.message_id.in_(ids), MessageVersion.replaced_at >= at)
        .order_by(MessageVersion.replaced_at)
    ):
        found.setdefault(version.message_id, version)
    return found


def readers(
    db: Session,
    conversation_id: uuid.UUID,
    at: datetime,
    among: frozenset[uuid.UUID] | None = None,
) -> set[uuid.UUID]:
    """Qui peut lire la conversation maintenant : c'est à eux que part une nouveauté. D'un canal
    privé, ses seuls membres encore dans l'équipe (RG-43).
    `among` : ne regarder que ces personnes (celles qui sont connectées)."""
    row = db.get(Conversation, conversation_id)
    if row is None:
        return set()
    if row.kind == "channel":
        candidates = everyone(db, at) if among is None else people(db, among, at)
        team = teams(db, {row.team_id})[row.team_id][0] if row.team_id else None
        return {uid for uid, p in candidates.items() if team and policy.in_team(p, team)}
    present = participants_of(db, [row.id]).get(row.id, {})
    kept = set(present) if among is None else set(present) & among
    rule = rule_of(row, present, teams(db, {row.team_id}) if row.team_id else {})
    return {uid for uid, p in people(db, kept, at).items() if policy.may_read(p, rule)}


def counterpart(seen: Seen, me: uuid.UUID) -> uuid.UUID | None:
    """L'autre personne d'une conversation privée."""
    return direct_other(seen.row, me) if seen.row.kind == "direct" else None


def pair_of(row: Conversation) -> list[uuid.UUID]:
    """Les deux personnes d'une conversation à deux."""
    return [uuid.UUID(part) for part in (row.direct_key or "").split(":")]


def direct_other(row: Conversation, one: uuid.UUID) -> uuid.UUID:
    pair = pair_of(row)
    return pair[1] if pair[0] == one else pair[0]


def may_write(db: Session, me: policy.Person, seen: Seen, at: datetime) -> PolicyDecision:
    other = counterpart(seen, me.id)
    return policy.may_write(me, seen.rule, person(db, other, at) if other else None)


def direct_key(one: uuid.UUID, two: uuid.UUID) -> str:
    return ":".join(sorted((str(one), str(two))))


def open_direct(db: Session, me: uuid.UUID, other: uuid.UUID, at: datetime) -> uuid.UUID:
    """La conversation privée de deux personnes, créée au premier échange."""
    key = direct_key(me, other)
    created: uuid.UUID | None = db.scalar(
        insert(Conversation)
        .values(kind="direct", direct_key=key, created_by=me, created_at=at)
        .on_conflict_do_nothing(index_elements=[Conversation.direct_key])
        .returning(Conversation.id)
    )
    if created is None:
        existing = db.scalars(select(Conversation.id).where(Conversation.direct_key == key)).one()
        return existing
    for uid in (me, other):
        add_participant(db, created, uid, by=me, at=at)
    return created


def hold(db: Session, conversation_id: uuid.UUID, *, alone: bool = False) -> None:
    """Un envoi en cours et l'arrivée d'une personne ne se croisent pas : sinon, un message pas
    encore validé échapperait à l'historique caché. Les envois ne s'attendent pas entre eux."""
    lock = func.pg_advisory_xact_lock if alone else func.pg_advisory_xact_lock_shared
    db.execute(select(lock(func.hashtextextended(str(conversation_id), 0))))


def last_seq(db: Session, conversation_id: uuid.UUID) -> int:
    return (
        db.scalar(select(func.max(Message.seq)).where(Message.conversation_id == conversation_id))
        or 0
    )


def add_participant(
    db: Session,
    conversation_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    by: uuid.UUID,
    at: datetime,
    share_history: bool = True,
) -> bool:
    """Faux si la personne y est déjà. Ce qui précède son arrivée n'est pas compté non lu."""
    hold(db, conversation_id, alone=True)
    last = last_seq(db, conversation_id)
    # L'historique partagé précède le groupe : caché avec le reste, même si rien n'y est écrit.
    before = select(Conversation.shared_until).where(Conversation.id == conversation_id)
    hidden = 0 if share_history else max(last, db.scalar(before) or 0)
    added = db.scalar(
        insert(Participant)
        .values(
            conversation_id=conversation_id,
            user_id=user_id,
            added_by=by,
            joined_at=at,
            joined_seq=last,
            hidden_until=hidden,
        )
        .on_conflict_do_nothing()
        .returning(Participant.id)
    )
    if added is None:
        return False
    set_state(db, conversation_id, user_id, read_until=last, unread=False)
    return True


def remove_participant(
    db: Session, conversation_id: uuid.UUID, user_id: uuid.UUID, at: datetime
) -> bool:
    # Un message en cours d'envoi compte encore dans son passage.
    hold(db, conversation_id, alone=True)
    row = db.get_one(Conversation, conversation_id)
    present = participants_of(db, [conversation_id]).get(conversation_id, {})
    name = group_title(row, present, user_id, given_names(db, present))[:NAME_LENGTH]
    removed = db.scalar(
        update(Participant)
        .where(
            Participant.conversation_id == conversation_id,
            Participant.user_id == user_id,
            Participant.left_at.is_(None),
        )
        .values(left_at=at, left_seq=last_seq(db, conversation_id), left_name=name)
        .returning(Participant.id)
    )
    return removed is not None


def set_state(
    db: Session, conversation_id: uuid.UUID, user_id: uuid.UUID, **values: int | bool | str
) -> None:
    statement = insert(ConversationState).values(
        conversation_id=conversation_id, user_id=user_id, **values
    )
    changed: dict[str, object] = dict(values)
    if "read_until" in values:
        # La lecture ne recule jamais (deux onglets, réponse en retard).
        changed["read_until"] = func.greatest(
            ConversationState.read_until, statement.excluded.read_until
        )
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[ConversationState.conversation_id, ConversationState.user_id],
            set_=changed,
        )
    )


def received(db: Session, people: set[uuid.UUID]) -> None:
    """Connectés : tout ce qui est écrit jusqu'ici leur est arrivé (coches, ADR-0063)."""
    last = select(func.coalesce(func.max(Message.seq), 0)).scalar_subquery()
    # Toujours dans le même ordre : deux arrivées simultanées ne se bloquent pas l'une l'autre.
    statement = insert(MessagingPreference).values(
        [{"user_id": uid, "received_until": last} for uid in sorted(people)]
    )
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[MessagingPreference.user_id],
            set_={"received_until": statement.excluded.received_until},
            where=MessagingPreference.received_until < statement.excluded.received_until,
        )
    )


def states(
    db: Session, me: uuid.UUID, conversations: list[Seen]
) -> dict[uuid.UUID, ConversationState]:
    """Réglages de la personne ; un canal découvert commence « tout lu »."""
    ids = [s.row.id for s in conversations]
    query = select(ConversationState).where(
        ConversationState.user_id == me, ConversationState.conversation_id.in_(ids)
    )
    found = {s.conversation_id: s for s in db.scalars(query)}
    missing = [i for i in ids if i not in found]
    if missing:
        # En une fois : la première ouverture peut en découvrir des centaines.
        last = {
            conversation_id: seq
            for conversation_id, seq in db.execute(
                select(Message.conversation_id, func.max(Message.seq))
                .where(Message.conversation_id.in_(missing))
                .group_by(Message.conversation_id)
            )
        }
        db.execute(
            insert(ConversationState)
            .values(
                [
                    {"conversation_id": i, "user_id": me, "read_until": last.get(i, 0)}
                    for i in sorted(missing)
                ]
            )
            .on_conflict_do_nothing()
        )
        found = {s.conversation_id: s for s in db.scalars(query)}
    return found


# --- Texte ---


def mentioned(body: str) -> set[uuid.UUID]:
    return {uuid.UUID(m) for m in MENTION.findall(body)}


def calls(body: str) -> set[str]:
    """Mentions de tous écrites dans le texte."""
    return set(CALL.findall(body))


def may_call(me: policy.Person, seen: Seen, body: str, before: str = "") -> PolicyDecision:
    """`before` : texte d'avant une correction, dont les mentions ont déjà été acceptées."""
    for word in sorted(calls(body) - calls(before)):
        decision = policy.may_call(me, seen.rule, word)
        if not decision.allowed:
            return decision
    return allow()


def with_names(body: str, known: Mapping[uuid.UUID, str], unknown: str) -> str:
    """Texte lisible : chaque mention remplacée par un nom."""
    text = MENTION.sub(lambda m: "@" + known.get(uuid.UUID(m.group(1)), unknown), body)
    return CALL.sub(lambda m: "@" + CALL_NAMES[m.group(1)], text)


# --- Temps réel ---


def announce_person(db: Session, user_id: uuid.UUID) -> None:
    """Une nouveauté pour cette personne seule : sa page relit sa liste."""
    announce_to(db, "later", user_id)


def announce_to(db: Session, kind: str, user_id: uuid.UUID, **ids: str) -> None:
    """À cette personne seule : l'appelant a déjà vérifié ses droits."""
    payload = json.dumps({"kind": kind, "to": str(user_id), **ids})
    db.execute(
        text("SELECT pg_notify(:channel, :payload)"), {"channel": CHANNEL, "payload": payload}
    )


def announce(
    db: Session, kind: str, conversation_id: uuid.UUID, *, by: uuid.UUID, **ids: str
) -> None:
    """Prévient les processus de l'API à la validation de la transaction (`NOTIFY`) : que des
    identifiants, jamais de texte."""
    payload = json.dumps({"kind": kind, "conversation": str(conversation_id), "by": str(by), **ids})
    db.execute(
        text("SELECT pg_notify(:channel, :payload)"), {"channel": CHANNEL, "payload": payload}
    )
