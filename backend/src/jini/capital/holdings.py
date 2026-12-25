"""Actions effectives d'un compte (RG-02, ADR-0030), calculées en SQL.

Module sans dépendance au circuit ni aux permissions : le calcul des droits (`roles_of`) s'en
sert à chaque requête. Un mouvement compte seulement s'il a un événement « effectif » (RG-06) :
le bénéficiaire reçoit ses actions, le cédant d'une cession les perd.
"""

import uuid
from collections.abc import Collection

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jini.capital.models import CapitalMovement, CapitalMovementEvent, Shareholder
from jini.db import reading


def effective_shares(db: Session, user_id: uuid.UUID) -> int:
    return effective_shares_of(db, [user_id])[user_id]


def shares_being_sold(db: Session, shareholder_id: uuid.UUID) -> int:
    """Actions engagées dans une cession en cours : ni effective, ni refusée, ni annulée."""
    closed = select(CapitalMovementEvent.movement_id).where(
        CapitalMovementEvent.kind.in_(("effective", "rejected", "cancelled"))
    )
    total = db.scalar(
        select(func.sum(CapitalMovement.shares)).where(
            CapitalMovement.type == "share_transfer",
            CapitalMovement.from_shareholder_id == shareholder_id,
            CapitalMovement.id.not_in(closed),
        )
    )
    return int(total or 0)


def effective_shares_of(db: Session, user_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Actions de plusieurs personnes, en un nombre fixe de requêtes ; 0 sans compte d'associé."""
    asked = frozenset(user_ids)
    return dict(reading.once(db, ("shares", asked), lambda: _effective_shares_of(db, asked)))


def _effective_shares_of(db: Session, user_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, int]:
    totals = dict.fromkeys(user_ids, 0)
    if not totals:
        return totals
    effective = select(CapitalMovementEvent.movement_id).where(
        CapitalMovementEvent.kind == "effective"
    )
    # Reçues, puis cédées.
    for side, sign in (
        (CapitalMovement.shareholder_id, 1),
        (CapitalMovement.from_shareholder_id, -1),
    ):
        for user_id, shares in db.execute(
            select(Shareholder.user_id, func.sum(CapitalMovement.shares))
            .join(CapitalMovement, side == Shareholder.id)
            .where(Shareholder.user_id.in_(user_ids), CapitalMovement.id.in_(effective))
            .group_by(Shareholder.user_id)
        ):
            totals[user_id] += sign * int(shares)
    return totals
