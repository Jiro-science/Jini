"""Actions effectives d'un compte (RG-02, ADR-0030), calculées en SQL.

Module sans dépendance au circuit ni aux permissions : le calcul des droits (`roles_of`) s'en
sert à chaque requête. Un mouvement compte seulement s'il a un événement « effectif » (RG-06) :
le bénéficiaire reçoit ses actions, le cédant d'une cession les perd.
"""

import uuid

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from jini.capital.models import CapitalMovement, CapitalMovementEvent, Shareholder


def effective_shares(db: Session, user_id: uuid.UUID) -> int:
    shareholder = db.scalar(select(Shareholder.id).where(Shareholder.user_id == user_id))
    if shareholder is None:
        return 0
    effective = select(CapitalMovementEvent.movement_id).where(
        CapitalMovementEvent.kind == "effective"
    )
    delta = case(
        (CapitalMovement.shareholder_id == shareholder, CapitalMovement.shares),
        else_=-CapitalMovement.shares,
    )
    total = db.scalar(
        select(func.coalesce(func.sum(delta), 0)).where(
            CapitalMovement.id.in_(effective),
            (CapitalMovement.shareholder_id == shareholder)
            | (CapitalMovement.from_shareholder_id == shareholder),
        )
    )
    return int(total or 0)
