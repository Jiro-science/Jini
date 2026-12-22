"""Messagerie : personnes, équipes, conversations visibles et envoi d'un message.

Toute lecture part de `conversation_for` ou de `visible_conversations` : l'appartenance est
vérifiée à chaque requête (RG-39), jamais déduite d'un identifiant reçu.
"""

import json
import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from jini.identity.models import FunctionAssignment, User
from jini.identity.permissions import roles_of
from jini.identity.roles import Function
from jini.messaging.models import (
    Conversation,
    ConversationState,
    Message,
    Participant,
    Team,
    TeamMember,
)
from jini.organisation.models import Department
from jini.policies import messaging as policy
from jini.policies.common import PolicyDecision

CHANNEL = "jini_messaging"
GENERAL = "Général"
# Mention dans le texte : @{identifiant}. L'interface affiche le nom.
MENTION = re.compile(r"@\{([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})\}")


# --- Personnes ---


def person(db: Session, user_id: uuid.UUID, at: datetime) -> policy.Person:
    """Rôles et pôles en cours ; sans rôle si le compte n'est pas actif."""
    user = db.get(User, user_id)
    if user is None or user.status != "active":
        return policy.Person(id=user_id)
    roles = roles_of(db, user_id, at)
    departments: set[uuid.UUID] = set()
    heads: set[uuid.UUID] = set()
    if roles.functions:
        for function, department in db.execute(
            select(FunctionAssignment.function, FunctionAssignment.department_id).where(
                FunctionAssignment.user_id == user_id,
                FunctionAssignment.department_id.is_not(None),
                FunctionAssignment.started_at <= at,
                or_(FunctionAssignment.ended_at.is_(None), FunctionAssignment.ended_at > at),
            )
        ):
            # Fonction d'une initialisation pas encore confirmée : sans effet (ADR-0022).
            if department is None or function not in {f.value for f in roles.functions}:
                continue
            departments.add(department)
            if function == Function.DEPARTMENT_HEAD.value:
                heads.add(department)
    return policy.Person(
        id=user_id,
        roles=frozenset(
            {*(f.value for f in roles.functions), *(c.value for c in roles.capacities)}
        ),
        departments=frozenset(departments),
        heads=frozenset(heads),
    )


def everyone(db: Session, at: datetime) -> dict[uuid.UUID, policy.Person]:
    """Toutes les personnes qui ont accès à la messagerie (moins de 100, SPEC §1.3)."""
    ids = db.scalars(select(User.id).where(User.status == "active"))
    found = {uid: person(db, uid, at) for uid in ids}
    return {uid: p for uid, p in found.items() if p.member}


# --- Équipes et conversations ---


def ensure_teams(db: Session, at: datetime) -> None:
    """L'équipe de l'entreprise et celle de chaque pôle, avec leur canal « Général » : créées à
    la première visite, puis à chaque nouveau pôle."""
    known = set(db.scalars(select(Team.department_id).where(Team.kind == "department")))
    company = db.scalar(select(Team.id).where(Team.kind == "company"))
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


def teams(db: Session) -> dict[uuid.UUID, tuple[policy.Team, str]]:
    """Chaque équipe vue par la règle, et son nom affiché."""
    departments = {d.id: d for d in db.scalars(select(Department))}
    members: dict[uuid.UUID, set[uuid.UUID]] = {}
    for team_id, user_id in db.execute(
        select(TeamMember.team_id, TeamMember.user_id).where(TeamMember.removed_at.is_(None))
    ):
        members.setdefault(team_id, set()).add(user_id)
    found = {}
    for row in db.scalars(select(Team)):
        department = departments.get(row.department_id) if row.department_id else None
        name = row.name or (department.name if department else "Toute l'entreprise")
        found[row.id] = (
            policy.Team(
                kind=row.kind,
                department=row.department_id,
                active=department.active if department else True,
                members=frozenset(members.get(row.id, set())),
            ),
            name,
        )
    return found


@dataclass(frozen=True)
class Seen:
    """Une conversation que la personne peut lire."""

    row: Conversation
    rule: policy.Conversation
    # Messages jusqu'à ce numéro : cachés (historique non partagé).
    hidden_until: int = 0


def _participants(
    db: Session, ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, dict[uuid.UUID, Participant]]:
    found: dict[uuid.UUID, dict[uuid.UUID, Participant]] = {}
    for row in db.scalars(
        select(Participant).where(
            Participant.conversation_id.in_(list(ids)), Participant.left_at.is_(None)
        )
    ):
        found.setdefault(row.conversation_id, {})[row.user_id] = row
    return found


def _seen(
    me: policy.Person,
    row: Conversation,
    present: dict[uuid.UUID, Participant],
    known_teams: dict[uuid.UUID, tuple[policy.Team, str]],
) -> Seen | None:
    team = known_teams[row.team_id][0] if row.team_id else None
    rule = policy.Conversation(kind=row.kind, participants=frozenset(present), team=team)
    if not policy.may_read(me, rule):
        return None
    mine = present.get(me.id)
    return Seen(row, rule, mine.hidden_until if mine else 0)


def visible_conversations(db: Session, me: policy.Person) -> list[Seen]:
    if not me.member:
        return []
    known = teams(db)
    mine = select(Participant.conversation_id).where(
        Participant.user_id == me.id, Participant.left_at.is_(None)
    )
    open_teams = [tid for tid, (team, _) in known.items() if policy.in_team(me, team)]
    rows = db.scalars(
        select(Conversation).where(
            or_(Conversation.id.in_(mine), Conversation.team_id.in_(open_teams))
        )
    ).all()
    present = _participants(db, [r.id for r in rows if r.kind != "channel"])
    found = [_seen(me, r, present.get(r.id, {}), known) for r in rows]
    return [s for s in found if s is not None]


def conversation_for(db: Session, me: policy.Person, conversation_id: uuid.UUID) -> Seen | None:
    row = db.get(Conversation, conversation_id)
    if row is None:
        return None
    return _seen(me, row, _participants(db, [row.id]).get(row.id, {}), teams(db))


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


def readers(
    db: Session,
    conversation_id: uuid.UUID,
    at: datetime,
    among: frozenset[uuid.UUID] | None = None,
) -> set[uuid.UUID]:
    """Qui peut lire la conversation maintenant : c'est à eux que part une nouveauté.
    `among` : ne regarder que ces personnes (celles qui sont connectées)."""
    row = db.get(Conversation, conversation_id)
    if row is None:
        return set()
    if row.kind == "channel":
        candidates = (
            everyone(db, at) if among is None else {uid: person(db, uid, at) for uid in among}
        )
        team = teams(db)[row.team_id][0] if row.team_id else None
        return {uid for uid, p in candidates.items() if team and policy.in_team(p, team)}
    present = _participants(db, [row.id]).get(row.id, {})
    kept = set(present) if among is None else set(present) & among
    return {uid for uid in kept if person(db, uid, at).member}


def counterpart(seen: Seen, me: uuid.UUID) -> uuid.UUID | None:
    """L'autre personne d'une conversation privée."""
    if seen.row.kind != "direct" or seen.row.direct_key is None:
        return None
    pair = [uuid.UUID(part) for part in seen.row.direct_key.split(":")]
    return pair[1] if pair[0] == me else pair[0]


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
    last = last_seq(db, conversation_id)
    added = db.scalar(
        insert(Participant)
        .values(
            conversation_id=conversation_id,
            user_id=user_id,
            added_by=by,
            joined_at=at,
            hidden_until=0 if share_history else last,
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
    removed = db.scalar(
        update(Participant)
        .where(
            Participant.conversation_id == conversation_id,
            Participant.user_id == user_id,
            Participant.left_at.is_(None),
        )
        .values(left_at=at)
        .returning(Participant.id)
    )
    return removed is not None


def set_state(
    db: Session, conversation_id: uuid.UUID, user_id: uuid.UUID, **values: int | bool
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
        for conversation_id in missing:
            set_state(db, conversation_id, me, read_until=last_seq(db, conversation_id))
        found = {s.conversation_id: s for s in db.scalars(query)}
    return found


# --- Texte ---


def mentioned(body: str) -> set[uuid.UUID]:
    return {uuid.UUID(m) for m in MENTION.findall(body)}


# --- Temps réel ---


def announce_person(db: Session, user_id: uuid.UUID) -> None:
    """Une nouveauté pour cette personne seule : sa page relit sa liste."""
    payload = json.dumps({"kind": "later", "to": str(user_id)})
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
