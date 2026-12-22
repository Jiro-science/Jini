"""Onglets de Jini dans le canal d'un pôle (SPEC §6.L, #194, RG-40).

Un onglet ne donne aucun droit : la page appelle la route du module, qui décide seule de ce qu'elle
rend. Ici, seulement quels onglets montrer, sans titre, montant ni compte.
"""

import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy.orm import Session

from jini.expenses.service import heads_of
from jini.identity.permissions import Permission, effective_permissions, roles_of
from jini.identity.sessions import CurrentSession

Tab = Literal["budget", "expenses", "documents"]


def tabs_of(
    db: Session, session: CurrentSession, department: uuid.UUID | None, at: datetime
) -> list[Tab]:
    if department is None:
        return []
    granted = effective_permissions(
        roles_of(db, session.user_id, at), session.amr, session.passkey_count
    )
    heads = session.user_id in heads_of(db, department, at)

    def opened(needed: Permission, everywhere: Permission) -> bool:
        return needed in granted and (everywhere in granted or heads)

    found: list[Tab] = []
    if opened(Permission.BUDGETS_READ, Permission.BUDGETS_READ_ALL):
        found.append("budget")
    if opened(Permission.EXPENSES_VALIDATE, Permission.EXPENSES_READ_ALL):
        found.append("expenses")
    if Permission.VAULT_USE in granted:
        found.append("documents")
    return found
