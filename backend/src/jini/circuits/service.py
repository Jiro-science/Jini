"""Règles en vigueur d'un circuit : le dernier réglage valide, sinon le circuit de la SPEC."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.circuits.models import CircuitRuleChange
from jini.db import reading
from jini.policies import capital, circuits, expenses

DEFAULTS: dict[str, circuits.Rules] = {
    "expense": expenses.DEFAULT_RULES,
    "capital": capital.DEFAULT_RULES,
}


def rules_for(db: Session, circuit: str) -> circuits.Rules:
    return reading.once(db, ("rules", circuit), lambda: _rules_for(db, circuit))


def _rules_for(db: Session, circuit: str) -> circuits.Rules:
    base = DEFAULTS[circuit]
    raw = db.scalar(
        select(CircuitRuleChange.config)
        .where(CircuitRuleChange.circuit == circuit)
        .order_by(CircuitRuleChange.seq.desc())
        .limit(1)
    )
    if raw is None:
        return base
    # Un réglage illisible ne s'applique jamais : le circuit de la SPEC reste en vigueur.
    return circuits.loads(raw, base) or base
