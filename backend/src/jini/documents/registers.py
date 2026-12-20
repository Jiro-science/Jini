"""Actes remplis depuis un registre (SPEC §6.H, ADR-0046, ADR-0048) : cession, procès-verbal.

Jini reprend ce qui est inscrit (noms, actions, montants, motifs) et ne complète jamais un
manque : une donnée absente devient « [à compléter] ». Aucun montant n'est arrondi.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jini.capital.models import CapitalMovement, CapitalMovementEvent, Shareholder
from jini.config import Settings
from jini.decisions.models import Decision, DecisionParticipant
from jini.organisation.models import PersonProfile
from jini.policies.amounts import in_words, xaf
from jini.signatures.service import today

MISSING = "[à compléter]"
FORMS = {
    "assembly": "assemblée",
    "written_consultation": "consultation écrite",
    "unanimous_act": "acte signé par tous les associés",
    "president": "décision du Président",
}


def _amount(value: Decimal | None, words: bool = False) -> str:
    if value is None or value != value.to_integral_value():
        return MISSING  # une fraction de franc se règle au registre, pas dans un acte
    shown = f"{xaf(int(value))} FCFA"
    return f"{shown} ({in_words(int(value))} francs CFA)" if words else shown


def _name(db: Session, user_id: uuid.UUID | None) -> str:
    profile = db.get(PersonProfile, user_id) if user_id else None
    return f"{profile.given_name} {profile.family_name}" if profile else MISSING


def _company(db: Session, settings: Settings, at: datetime) -> dict[str, str]:
    effective = select(CapitalMovementEvent.movement_id).where(
        CapitalMovementEvent.kind == "effective"
    )
    # Capital social : souscriptions effectives du registre (RG-06).
    capital = db.scalar(
        select(func.sum(CapitalMovement.amount_xaf)).where(
            CapitalMovement.type == "subscription", CapitalMovement.id.in_(effective)
        )
    )
    return {
        "societe": settings.company_name,
        "siege": settings.company_address or MISSING,
        "rccm": settings.company_rccm or MISSING,
        "capital_social": _amount(capital),
        "date_du_jour": today(at),
    }


def transfer_values(
    db: Session, settings: Settings, movement_id: uuid.UUID, at: datetime
) -> tuple[str, dict[str, str]] | None:
    """Titre du document et valeurs d'une cession ; None si ce n'en est pas une."""
    movement = db.get(CapitalMovement, movement_id)
    if movement is None or movement.type != "share_transfer":
        return None
    buyer = db.get(Shareholder, movement.shareholder_id)
    seller = (
        db.get(Shareholder, movement.from_shareholder_id) if movement.from_shareholder_id else None
    )
    total = movement.amount_xaf
    names = {
        "nom_cedant": _name(db, seller.user_id if seller else None),
        "nom_cessionnaire": _name(db, buyer.user_id if buyer else None),
    }
    title = f"{names['nom_cedant']} à {names['nom_cessionnaire']}"
    return title, _company(db, settings, at) | names | {
        "nombre_actions": xaf(movement.shares),
        "prix_par_action": _amount(total / movement.shares if movement.shares else None),
        "prix_total": _amount(total, words=True),
        "date_cession": f"{movement.occurred_on:%d/%m/%Y}",
    }


def decision_values(
    db: Session, settings: Settings, decision_id: uuid.UUID, at: datetime
) -> tuple[str, dict[str, str]] | None:
    decision = db.get(Decision, decision_id)
    if decision is None:
        return None
    participants = [
        _name(db, p.user_id) if p.user_id else (p.name or "")
        for p in db.scalars(
            select(DecisionParticipant).where(DecisionParticipant.decision_id == decision.id)
        )
    ]
    return decision.title, _company(db, settings, at) | {
        "decision": decision.title,
        "date_decision": f"{decision.decided_on:%d/%m/%Y}",
        "forme_decision": FORMS.get(decision.form or "", MISSING),
        "participants": ", ".join(p for p in participants if p) or MISSING,
        "decision_prise": decision.summary,
        "motifs": decision.grounds or MISSING,
    }
