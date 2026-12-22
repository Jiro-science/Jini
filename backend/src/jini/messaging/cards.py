"""Carte d'une dépense, d'un document ou d'un objectif dans un message (SPEC §6.L, RG-40, #192).

Le message ne garde que le type et l'identifiant. À chaque affichage, la fiche est relue avec les
droits de la personne qui lit, par les règles du module d'origine : aucune règle n'est recopiée
ici. Sans droit, il ne reste rien à montrer : ni titre, ni montant, ni type.
"""

import uuid
from collections.abc import Iterable
from decimal import Decimal
from typing import Literal

from fastapi import Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.company_settings.service import current
from jini.expenses import routes as expenses
from jini.expenses.models import Expense
from jini.expenses.service import threshold
from jini.identity.permissions import Permission, effective_permissions, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.objectives import routes as objectives
from jini.vault import routes as vault
from jini.vault.models import VaultDocument

CardKind = Literal["expense", "document", "objective"]
Ref = tuple[str, uuid.UUID]
TITLE = 200


class CardIn(BaseModel):
    kind: CardKind
    id: uuid.UUID


class CardContent(BaseModel):
    kind: CardKind
    id: uuid.UUID
    title: str
    # Statut de la dépense ou de l'objectif, catégorie du document : un code, traduit à l'écran.
    detail: str
    amount_xaf: Decimal | None = None


class CardOut(BaseModel):
    # Vide : « Vous n'avez pas accès à cet élément ».
    content: CardContent | None


def visible(
    request: Request, db: Session, session: CurrentSession, refs: Iterable[Ref]
) -> dict[Ref, CardContent]:
    """Les fiches que cette session voit aussi dans leur propre module ; les autres manquent."""
    wanted: dict[str, set[uuid.UUID]] = {}
    for kind, identifier in refs:
        wanted.setdefault(kind, set()).add(identifier)
    if not wanted:
        return {}
    at = now(request)
    granted = effective_permissions(
        roles_of(db, session.user_id, at), session.amr, session.passkey_count
    )
    found: list[CardContent] = []
    if "expense" in wanted and Permission.EXPENSES_READ in granted:
        query = select(Expense).where(Expense.id.in_(wanted["expense"]))
        scope = expenses._visible(db, session, at)
        rows = list(db.scalars(query if scope is None else query.where(scope)))
        limit = threshold(current(request, db))
        found += [
            CardContent(
                kind="expense",
                id=e.id,
                title=e.description[:TITLE],
                # Payée ou en retard dit plus qu'« approuvée ».
                detail=e.payment_status or e.status,
                amount_xaf=e.amount_xaf,
            )
            for e in expenses._out(db, rows, session.user_id, at, limit)
        ]
    if "document" in wanted and Permission.VAULT_USE in granted:
        reader = vault._viewer(db, session, at)
        documents = select(VaultDocument).where(VaultDocument.id.in_(wanted["document"]))
        found += [
            CardContent(kind="document", id=d.id, title=d.title, detail=d.category)
            for d in db.scalars(documents)
            if vault._can_see(db, reader, d)
        ]
    if "objective" in wanted and Permission.OBJECTIVES_USE in granted:
        viewer = objectives._viewer(db, session, at)
        seen = [o for o in objectives._visible(db, viewer) if o.id in wanted["objective"]]
        found += [
            CardContent(kind="objective", id=o.id, title=o.title, detail=o.status)
            for o in objectives._out(db, seen, viewer)
        ]
    return {(c.kind, c.id): c for c in found}
