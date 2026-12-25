"""Valeurs statutaires en vigueur (SPEC §7.1) : la dernière proposition effective de chaque clé."""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.capital.circuit import Circuit, events_of, is_effective
from jini.capital.service import objection_period
from jini.company_settings.service import tuned
from jini.config import Settings
from jini.db import reading
from jini.policies.capital import ObjectionPeriod
from jini.policies.dividends import Statutes
from jini.statutes.models import StatutoryChange, StatutoryChangeEvent

CIRCUIT = Circuit("statutory_change", StatutoryChange, StatutoryChangeEvent, "change_id")


@dataclass(frozen=True)
class InForce:
    value: str
    since: datetime


def in_force(db: Session, at: datetime, period: ObjectionPeriod) -> dict[str, InForce]:
    return dict(reading.once(db, ("statutes", period), lambda: _in_force(db, at, period), at))


def _in_force(db: Session, at: datetime, period: ObjectionPeriod) -> dict[str, InForce]:
    rows = db.scalars(select(StatutoryChange)).all()
    events = events_of(db, CIRCUIT, [row.id for row in rows])
    found: dict[str, InForce] = {}
    for row in rows:
        if not is_effective(row, events[row.id], at, period):
            continue
        since = max(e.at for e in events[row.id] if e.kind.value == "effective")
        current = found.get(row.key)
        if current is None or since > current.since:
            found[row.key] = InForce(row.value, since)
    return found


def dividend_statutes(db: Session, at: datetime, period: ObjectionPeriod) -> Statutes:
    values = in_force(db, at, period)

    def number(key: str) -> Decimal | None:
        return Decimal(values[key].value) if key in values else None

    rule = values.get("dividend_rule")
    return Statutes(
        number("legal_reserve_rate"),
        number("legal_reserve_cap"),
        rule.value if rule else None,
    )


def objection_days(db: Session, settings: object) -> int:
    """Délai d'opposition des fondateurs (§5.2) : le paramètre statutaire s'il est en vigueur,
    sinon la configuration (7 jours par défaut)."""
    # L'effet d'une valeur se lit sur ses événements : le délai passé ici n'y change rien.
    values = in_force(db, datetime.now(UTC), objection_period(1))
    if "founders_objection_days" in values:
        return int(values["founders_objection_days"].value)
    return int(getattr(settings, "capital_objection_days", 7))


def objection_terms(db: Session, settings: Settings) -> ObjectionPeriod:
    """Les deux délais d'opposition en vigueur : après la validation, et après une levée (réglage
    courant, ADR-0057)."""
    after_lift = tuned(db, settings).capital_lift_objection_days
    return objection_period(objection_days(db, settings), after_lift)
