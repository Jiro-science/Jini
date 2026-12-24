"""Dividendes : situation du capital à la date de la décision et pré-remplissage (RG-09)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.capital.circuit import Circuit, events_of, is_effective
from jini.capital.models import CapitalMovement
from jini.capital.service import current_status, positions
from jini.capital.service import events_of as movement_events
from jini.dividends.models import DividendDistribution, DividendEvent
from jini.policies.capital import MovementStatus, ObjectionPeriod
from jini.policies.dividends import Holding

CIRCUIT = Circuit("dividend_distribution", DividendDistribution, DividendEvent, "distribution_id")


def holdings_at(db: Session, day: date, at: datetime, period: ObjectionPeriod) -> list[Holding]:
    """Actions et capital libéré de chacun d'après les mouvements effectifs datés au plus tard
    du jour de la décision (la date du mouvement fait foi, pas celle de sa saisie)."""
    rows = list(db.scalars(select(CapitalMovement).where(CapitalMovement.occurred_on <= day)))
    events = movement_events(db, [r.id for r in rows])
    statuses = {r.id: current_status(r, events[r.id], at, period) for r in rows}
    return [
        Holding(shareholder, max(position.shares, 0), position.paid_xaf)
        for shareholder, position in positions(rows, statuses).items()
    ]


def subscribed_capital(db: Session, day: date, at: datetime, period: ObjectionPeriod) -> Decimal:
    """Pré-remplissage du capital social : souscriptions effectives à la date de la décision."""
    rows = list(
        db.scalars(
            select(CapitalMovement).where(
                CapitalMovement.occurred_on <= day, CapitalMovement.type == "subscription"
            )
        )
    )
    events = movement_events(db, [r.id for r in rows])
    return sum(
        (
            r.amount_xaf
            for r in rows
            if current_status(r, events[r.id], at, period) is MovementStatus.EFFECTIVE
        ),
        Decimal(0),
    )


def reserve_so_far(db: Session, at: datetime, period: ObjectionPeriod) -> Decimal:
    """Pré-remplissage : dotations des distributions effectives enregistrées dans Jini."""
    rows = db.scalars(select(DividendDistribution)).all()
    events = events_of(db, CIRCUIT, [r.id for r in rows])
    return sum(
        (r.reserve_allocation_xaf for r in rows if is_effective(r, events[r.id], at, period)),
        Decimal(0),
    )


def shareholder_names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    from jini.capital.models import Shareholder
    from jini.organisation.models import PersonProfile

    rows = db.execute(
        select(Shareholder.id, PersonProfile.given_name, PersonProfile.family_name)
        .join(PersonProfile, PersonProfile.user_id == Shareholder.user_id)
        .where(Shareholder.id.in_(ids))
    ).all()
    return {sid: f"{given} {family}" for sid, given, family in rows}
