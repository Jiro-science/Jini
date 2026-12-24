"""Patrimoine (SPEC §6.E, lot 4) : qui gère les biens, statut d'une fiche, changements d'état.

Qui gère est un **réglage du Président** (`asset_managers`, porteur 18/11/2026) :
- `finance_president` (par défaut) : la finance et le Président enregistrent et gèrent tout ;
- `department_heads` : en plus, un responsable de pôle gère les biens de son pôle ;
- `everyone_declares` : en plus, chacun déclare un bien ; la finance ou le Président confirment la
  fiche d'un bien déclaré par quelqu'un qui ne gère pas.

Statut d'une fiche (porteur, 18/11/2026) :
- achat (`purchase`) : la dépense est créée en même temps (RG-14) et suit le circuit 5.3 ; le
  bien est **en attente** puis **confirmé** quand la dépense est approuvée, **annulé** si elle est
  refusée ;
- apport en nature : confirmé quand le mouvement de capital est effectif, annulé s'il est refusé
  ou annulé ;
- don : confirmé à la saisie par une personne qui gère, sinon à la confirmation.

États (`new`, `good`, `needs_repair`, `out_of_service`, `sold`) : un pourquoi est obligatoire
pour `out_of_service` et `sold` ; `sold` est définitif.
Interface pure ; tests/test_policies_assets.py en est la spécification (D24).
"""

import uuid
from dataclasses import dataclass, field
from enum import StrEnum

from jini.policies.common import PolicyDecision, allow, block

MODES = ("finance_president", "department_heads", "everyone_declares")
STATES = ("new", "good", "needs_repair", "out_of_service", "sold")
REASON_REQUIRED = frozenset({"out_of_service", "sold"})
ORIGINS = ("purchase", "donation", "in_kind_contribution")


class AssetStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class Actor:
    id: uuid.UUID
    # Finance ou Président.
    central: bool = False
    # Pôles dont la personne est responsable.
    heads: frozenset[uuid.UUID] = field(default_factory=frozenset)


def manages(mode: str, actor: Actor, department: uuid.UUID | None) -> bool:
    if actor.central:
        return True
    return mode in ("department_heads", "everyone_declares") and (
        department is not None and department in actor.heads
    )


def may_declare(mode: str, actor: Actor, department: uuid.UUID | None) -> PolicyDecision:
    if manages(mode, actor, department) or mode == "everyone_declares":
        return allow()
    return block("Seules les personnes qui gèrent le patrimoine enregistrent un bien")


def may_manage(mode: str, actor: Actor, department: uuid.UUID | None) -> PolicyDecision:
    if manages(mode, actor, department):
        return allow()
    return block("Ce bien est géré par la finance et le Président (réglage du Président)")


def status(
    origin: str,
    *,
    expense: str | None = None,
    movement: str | None = None,
    confirmed: bool = False,
    declared_by_manager: bool = False,
) -> AssetStatus:
    """`expense` : statut de la dépense d'achat ; `movement` : statut du mouvement d'apport."""
    if origin == "purchase":
        if expense == "approved":
            return AssetStatus.CONFIRMED
        if expense in ("rejected", "cancelled"):
            return AssetStatus.CANCELLED
        return AssetStatus.PENDING
    if origin == "in_kind_contribution":
        if movement == "effective":
            return AssetStatus.CONFIRMED
        if movement in ("rejected", "cancelled"):
            return AssetStatus.CANCELLED
        return AssetStatus.PENDING
    if confirmed or declared_by_manager:
        return AssetStatus.CONFIRMED
    return AssetStatus.PENDING


def may_confirm(
    actor: Actor, declarer: uuid.UUID, origin: str, current: AssetStatus
) -> PolicyDecision:
    """Confirmer un don déclaré : la finance ou le Président, jamais le déclarant (§5.1)."""
    if origin != "donation" or current is not AssetStatus.PENDING:
        return block("Cette fiche n'attend pas de confirmation")
    if actor.id == declarer:
        return block("Personne ne confirme sa propre déclaration")
    if not actor.central:
        return block("La finance ou le Président confirment")
    return allow()


def may_change_state(current: str, new: str, reason: str | None) -> PolicyDecision:
    if new not in STATES:
        return block("État inconnu")
    if current == "sold":
        return block("Un bien vendu ne change plus d'état")
    if new == current:
        return block("Le bien est déjà dans cet état")
    if new in REASON_REQUIRED and not (reason and len(reason.strip()) >= 3):
        return block("Pourquoi obligatoire pour un bien hors service ou vendu")
    return allow()
