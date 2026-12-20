"""Qui est, ou a été, salarié : pour ne proposer « Mes fiches de paie » qu'à qui en aura."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.identity.permissions import Roles
from jini.payroll.models import EmploymentContract, Payslip


def employed(db: Session, user_id: uuid.UUID, roles: Roles) -> bool:
    """Une fonction en cours, un contrat ou une fiche déjà déposée : une personne partie garde
    ainsi l'accès à ses anciennes fiches. Un associé sans fonction n'est pas salarié."""
    if roles.functions:
        return True
    return any(
        db.scalar(select(model.id).where(model.user_id == user_id).limit(1)) is not None
        for model in (EmploymentContract, Payslip)
    )
