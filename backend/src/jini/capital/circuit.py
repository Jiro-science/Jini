"""Circuit 5.2 réutilisé hors des mouvements (paramètres statutaires §5.5, dividendes §6.B).

Même règle (`jini.policies.capital`) : la finance propose, le Président valide (jamais l'auteur),
tout fondateur peut s'opposer pendant le délai, effectif ensuite. Chaque événement va dans sa
table en ajout seul et dans la chaîne d'audit « capital » ; validation et effet sont ancrés
immédiatement (RG-32). Ce module ne fait que traduire la base en objets de la règle.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.notify import notify
from jini.capital.service import CHAIN, holders
from jini.identity.sessions import CurrentSession, now
from jini.integrity.anchoring import request_anchor
from jini.mail import NotificationTitle
from jini.policies.capital import (
    EventKind,
    Movement,
    MovementEvent,
    MovementStatus,
    ObjectionPeriod,
    becomes_effective,
    completes,
    may_oppose,
    may_validate,
    status,
)


@dataclass(frozen=True)
class Circuit:
    resource_type: str
    # Modèle de l'objet (colonnes `id`, `proposed_by`) et de ses événements.
    model: Any
    event_model: Any
    # Colonne des événements qui désigne l'objet.
    link: str


def events_of(
    db: Session, circuit: Circuit, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[MovementEvent]]:
    found: dict[uuid.UUID, list[MovementEvent]] = {i: [] for i in ids}
    column = getattr(circuit.event_model, circuit.link)
    rows = db.scalars(
        select(circuit.event_model).where(column.in_(ids)).order_by(circuit.event_model.occurred_at)
    )
    for row in rows:
        found[getattr(row, circuit.link)].append(
            MovementEvent(EventKind(row.kind), row.actor_id, row.occurred_at)
        )
    return found


def as_policy(row: Any, events: list[MovementEvent]) -> Movement:
    # Personne n'est « partie » : ni un paramètre ni une distribution ne profite à un seul.
    return Movement(row.proposed_by, frozenset(), tuple(events))


def status_of(row: Any, events: list[MovementEvent], at: datetime, period: ObjectionPeriod) -> str:
    return status(as_policy(row, events), at, period).value


def record(
    db: Session,
    circuit: Circuit,
    resource_id: uuid.UUID,
    kind: EventKind | str,
    *,
    actor: uuid.UUID | None,
    at: datetime,
    reason: str | None = None,
    context: Context | None = None,
    after: dict[str, object] | None = None,
) -> None:
    """Proposition (`proposed`) ou événement du circuit, chaîné (UUID et codes seulement)."""
    code = kind.value if isinstance(kind, EventKind) else kind
    if isinstance(kind, EventKind):
        db.add(
            circuit.event_model(
                **{circuit.link: resource_id},
                kind=code,
                actor_id=actor,
                reason=reason,
                occurred_at=at,
            )
        )
    record_event(
        db,
        category=Category.BUSINESS,
        action=f"{circuit.resource_type}.{code}",
        actor_id=actor,
        resource_type=circuit.resource_type,
        resource_id=resource_id,
        occurred_at=at,
        after=after,
        rationale=reason,
        context=context,
        chain=CHAIN,
    )
    if code in ("validated", "effective"):
        request_anchor(db, f"{circuit.resource_type}.{code}", at)


def locked(db: Session, circuit: Circuit, resource_id: uuid.UUID) -> Any:
    """Verrou consultatif (tables en ajout seul : pas de SELECT FOR UPDATE)."""
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.{circuit.resource_type}.{resource_id}"},
    )
    row = db.get(circuit.model, resource_id)
    if row is None:
        raise HTTPException(
            status_code=404, detail={"code": "not_found", "message": "Élément introuvable."}
        )
    return row


def act(
    request: Request,
    db: Session,
    session: CurrentSession,
    circuit: Circuit,
    resource_id: uuid.UUID,
    kind: EventKind,
    reason: str | None,
    period: ObjectionPeriod,
    context: Context,
) -> str:
    """Valider, refuser ou s'opposer selon `policies.capital` ; renvoie le nouveau statut."""
    instant = now(request)
    row = locked(db, circuit, resource_id)
    events = events_of(db, circuit, [row.id])[row.id]
    role_holders = holders(db, instant)
    check = may_oppose if kind is EventKind.OPPOSED else may_validate
    decision = check(session.user_id, as_policy(row, events), role_holders, instant, period)
    if not decision.allowed:
        raise HTTPException(
            status_code=403,
            detail={
                "code": f"{circuit.resource_type}_{kind.value}_refused",
                "message": decision.reason or "Refusé.",
            },
        )
    # Circuit réglable : une validation qui n'est pas la dernière exigée est un visa.
    if kind is EventKind.VALIDATED and not completes(
        as_policy(row, events), role_holders, session.user_id
    ):
        kind = EventKind.ENDORSED
    record(
        db, circuit, row.id, kind, actor=session.user_id, at=instant, reason=reason, context=context
    )
    db.flush()
    if kind is EventKind.VALIDATED:
        db.commit()
        notify(
            db,
            request.app.state.mail_sender,
            role_holders.founders,
            NotificationTitle.CAPITAL_OBJECTION_OPEN,
        )
    events = events_of(db, circuit, [row.id])[row.id]
    return status_of(row, events, instant, period)


def make_effective(engine: Engine, circuit: Circuit, at: datetime, period: ObjectionPeriod) -> int:
    """Worker : validés, délai d'opposition écoulé sans suspension → effectifs (ancrés)."""
    done = 0
    with Session(engine) as db, db.begin():
        column = getattr(circuit.event_model, circuit.link)
        validated = select(column).where(circuit.event_model.kind == EventKind.VALIDATED.value)
        rows = db.scalars(select(circuit.model).where(circuit.model.id.in_(validated))).all()
        events = events_of(db, circuit, [row.id for row in rows])
        for row in rows:
            if becomes_effective(as_policy(row, events[row.id]), at, period):
                record(db, circuit, row.id, EventKind.EFFECTIVE, actor=None, at=at)
                done += 1
    return done


def is_effective(
    row: Any, events: list[MovementEvent], at: datetime, period: ObjectionPeriod
) -> bool:
    return status(as_policy(row, events), at, period) is MovementStatus.EFFECTIVE
