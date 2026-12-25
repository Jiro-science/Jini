"""Registre du capital : lecture, circuit et répartition (SPEC §5.2, §6.B, RG-05, RG-06, RG-34).

La règle (qui propose, qui valide, qui s'oppose, quand c'est effectif) est celle de
`jini.policies.capital` ; ce module traduit la base en objets de la règle, écrit les événements
(table en ajout seul et chaîne d'audit « capital ») et calcule la répartition à partir des seuls
mouvements effectifs.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Engine, select, union
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.models import CapitalMovement, CapitalMovementEvent, Shareholder
from jini.circuits.service import rules_for
from jini.db import reading
from jini.identity.models import CapacityAssignment, FunctionAssignment, User
from jini.identity.permissions import roles_of_many
from jini.identity.roles import Capacity, Function
from jini.integrity.anchoring import request_anchor
from jini.mail import MailSender
from jini.policies.capital import (
    EventKind,
    Holders,
    Movement,
    MovementEvent,
    MovementStatus,
    ObjectionPeriod,
    becomes_effective,
    status,
)

CHAIN = "capital"


def objection_period(days: int, after_lift_days: int = 3) -> ObjectionPeriod:
    return ObjectionPeriod(timedelta(days=days), timedelta(days=after_lift_days))


def holders(db: Session, at: datetime) -> Holders:
    """Titulaires actuels des rôles du circuit (initialisation non confirmée exclue, RG-01)."""
    return reading.once(db, "holders", lambda: _holders(db, at), at)


def _holders(db: Session, at: datetime) -> Holders:
    candidates = db.scalars(
        union(
            select(FunctionAssignment.user_id).where(
                FunctionAssignment.function.in_(
                    [Function.PRESIDENT, Function.FINANCE, Function.GENERAL_MANAGER]
                )
            ),
            select(CapacityAssignment.user_id).where(
                CapacityAssignment.capacity == Capacity.FOUNDER
            ),
        )
    ).all()
    active = set(
        db.scalars(select(User.id).where(User.id.in_(candidates), User.status == "active"))
    )
    presidents, finance, founders, managers = set(), set(), set(), set()
    for user_id, roles in roles_of_many(db, active, at).items():
        if Function.PRESIDENT in roles.functions:
            presidents.add(user_id)
        if Function.FINANCE in roles.functions:
            finance.add(user_id)
        if Capacity.FOUNDER in roles.capacities:
            founders.add(user_id)
        if Function.GENERAL_MANAGER in roles.functions:
            managers.add(user_id)
    return Holders(
        frozenset(presidents),
        frozenset(finance),
        frozenset(founders),
        frozenset(managers),
        rules_for(db, "capital"),
    )


def shareholder_ranks(db: Session) -> dict[uuid.UUID, int]:
    """Rang d'enregistrement de chaque associé, à partir de 0. Il ne change jamais : il fixe la
    couleur d'une personne dans tous les graphiques."""
    ids = db.scalars(select(Shareholder.id).order_by(Shareholder.registered_at, Shareholder.id))
    return {shareholder: rank for rank, shareholder in enumerate(ids)}


def shareholder_users(db: Session) -> dict[uuid.UUID, uuid.UUID]:
    """Compte de chaque associé."""
    return {sid: uid for sid, uid in db.execute(select(Shareholder.id, Shareholder.user_id))}


def parties(row: CapitalMovement, users: dict[uuid.UUID, uuid.UUID]) -> frozenset[uuid.UUID]:
    ids = [row.shareholder_id, row.from_shareholder_id]
    return frozenset(users[i] for i in ids if i is not None and i in users)


def events_of(db: Session, movement_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[MovementEvent]]:
    found: dict[uuid.UUID, list[MovementEvent]] = {m: [] for m in movement_ids}
    rows = db.scalars(
        select(CapitalMovementEvent)
        .where(CapitalMovementEvent.movement_id.in_(movement_ids))
        .order_by(CapitalMovementEvent.occurred_at)
    )
    for row in rows:
        found[row.movement_id].append(
            MovementEvent(EventKind(row.kind), row.actor_id, row.occurred_at)
        )
    return found


def as_policy(
    row: CapitalMovement, users: dict[uuid.UUID, uuid.UUID], events: list[MovementEvent]
) -> Movement:
    return Movement(row.proposed_by, parties(row, users), tuple(events))


def record(
    db: Session,
    row: CapitalMovement,
    kind: EventKind,
    *,
    actor: uuid.UUID | None,
    at: datetime,
    reason: str | None = None,
    context: Context | None = None,
) -> None:
    """Événement du circuit : table en ajout seul + chaîne « capital » (UUID et codes, D48)."""
    db.add(
        CapitalMovementEvent(
            movement_id=row.id, kind=kind.value, actor_id=actor, reason=reason, occurred_at=at
        )
    )
    record_event(
        db,
        category=Category.BUSINESS,
        action=f"capital_movement.{kind.value}",
        actor_id=actor,
        resource_type="capital_movement",
        resource_id=row.id,
        occurred_at=at,
        after={"type": row.type, "shares": row.shares, "amount_xaf": row.amount_xaf},
        rationale=reason,
        context=context,
        chain=CHAIN,
    )
    # RG-32 : ancrage immédiat après une validation ou un effet.
    if kind in (EventKind.VALIDATED, EventKind.EFFECTIVE):
        request_anchor(db, f"capital_movement.{kind.value}", at)


@dataclass
class Position:
    """Ligne d'un associé : actions effectives, souscrit, libéré (RG-06, RG-34)."""

    shares: int = 0
    subscribed_xaf: Decimal = Decimal(0)
    paid_xaf: Decimal = Decimal(0)
    next_due: date | None = None
    pending: list[uuid.UUID] = field(default_factory=list)

    @property
    def remaining_xaf(self) -> Decimal:
        return max(self.subscribed_xaf - self.paid_xaf, Decimal(0))


def positions(
    rows: list[CapitalMovement], statuses: dict[uuid.UUID, MovementStatus]
) -> dict[uuid.UUID, Position]:
    """Répartition calculée à partir des seuls mouvements effectifs (RG-06)."""
    result: dict[uuid.UUID, Position] = {}

    def of(shareholder: uuid.UUID) -> Position:
        return result.setdefault(shareholder, Position())

    for row in rows:
        if statuses[row.id] is not MovementStatus.EFFECTIVE:
            continue
        owner = of(row.shareholder_id)
        owner.shares += row.shares
        if row.type == "share_transfer" and row.from_shareholder_id is not None:
            of(row.from_shareholder_id).shares -= row.shares
        if row.type == "subscription":
            owner.subscribed_xaf += row.amount_xaf
            if row.due_date and (owner.next_due is None or row.due_date < owner.next_due):
                owner.next_due = row.due_date
        if row.type == "capital_payment":
            owner.paid_xaf += row.amount_xaf
    for position in result.values():
        if position.remaining_xaf == 0:
            position.next_due = None
    return result


def make_effective(engine: Engine, at: datetime, period: ObjectionPeriod) -> int:
    """Worker : mouvements validés dont le délai d'opposition est écoulé sans suspension."""
    done = 0
    with Session(engine) as db, db.begin():
        users = shareholder_users(db)
        validated = db.scalars(
            select(CapitalMovement).where(
                CapitalMovement.id.in_(
                    select(CapitalMovementEvent.movement_id).where(
                        CapitalMovementEvent.kind == EventKind.VALIDATED.value
                    )
                )
            )
        ).all()
        events = events_of(db, [row.id for row in validated])
        for row in validated:
            if becomes_effective(as_policy(row, users, events[row.id]), at, period):
                record(db, row, EventKind.EFFECTIVE, actor=None, at=at)
                done += 1
    return done


def current_status(
    row: CapitalMovement, events: list[MovementEvent], at: datetime, period: ObjectionPeriod
) -> MovementStatus:
    return status(Movement(row.proposed_by, frozenset(), tuple(events)), at, period)


def unverified_owner_emails(db: Session) -> list[str]:
    """Adresses des associés actifs qui ont au moins une ligne effective non vérifiée (D20)."""
    from jini.capital.models import CapitalLineVerification
    from jini.organisation.models import PersonProfile

    effective = select(CapitalMovementEvent.movement_id).where(
        CapitalMovementEvent.kind == EventKind.EFFECTIVE.value
    )
    users = shareholder_users(db)
    owners: set[uuid.UUID] = set()
    for row in db.scalars(select(CapitalMovement).where(CapitalMovement.id.in_(effective))):
        for shareholder in (row.shareholder_id, row.from_shareholder_id):
            if shareholder is None or shareholder not in users:
                continue
            user_id = users[shareholder]
            done = db.scalar(
                select(CapitalLineVerification.id).where(
                    CapitalLineVerification.movement_id == row.id,
                    CapitalLineVerification.user_id == user_id,
                )
            )
            if done is None:
                owners.add(user_id)
    if not owners:
        return []
    return sorted(
        email
        for email in db.scalars(
            select(PersonProfile.email)
            .join(User, User.id == PersonProfile.user_id)
            .where(PersonProfile.user_id.in_(owners), User.status == "active")
        )
        if email
    )


def remind_unverified(engine: Engine, sender: MailSender, at: datetime) -> int:
    """Relance du lundi : une ligne non vérifiée le reste, jamais de confirmation automatique."""
    from jini.mail import JiniPath, MailSendError, NotificationAction, NotificationTitle

    if at.weekday() != 0:
        return 0
    with Session(engine) as db:
        emails = unverified_owner_emails(db)
    sent = 0
    for email in emails:
        try:
            sender.send(
                (email,),
                NotificationAction(
                    NotificationTitle.CAPITAL_LINES_TO_VERIFY, JiniPath("/capital/registre")
                ),
            )
            sent += 1
        except MailSendError:
            continue
    return sent
