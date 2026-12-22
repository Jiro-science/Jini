"""Objectifs (SPEC §6.G, lot 5) : qui voit, qui modifie, statut et avancement.

- **Confidentialité** : `all` (toute personne connectée) ; `management_and_shareholders` (Président,
  directeur général, finance, responsables de pôle, fondateurs, associés) ; `founders` (fondateurs
  seulement). Le porteur voit toujours son objectif.
- **Création** : la direction (Président, directeur général, finance, responsables de pôle) —
  choix prudent, journal #83.
- **Détails** (porteur, 18/11/2026 : « l'objectif global, c'est bon que tout le monde le voie ;
  dans les détails, non ») : le pourquoi, les déclinaisons et l'historique ne sont montrés qu'au
  porteur, à la direction et aux fondateurs ; les autres voient le titre, le statut, la
  priorité et l'avancement.
- **Modification** : le porteur et la direction. Les objectifs par pôle ne sont pas développés
  pour l'instant (porteur, 18/11/2026) : les pôles concernés ne donnent plus de droit.
- **Statut** : `to_do`, `in_progress`, `blocked`, `achieved`, `abandoned` ; l'abandon exige un
  pourquoi ; un objectif atteint ou abandonné ne change plus.
- **Avancement** : part des déclinaisons atteintes, les déclinaisons abandonnées écartées ; aucun
  avancement sans déclinaison.
Interface pure ; tests/test_policies_objectives.py en est la spécification (D24).
"""

import uuid
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from jini.policies.common import PolicyDecision, allow, block

STATUSES = ("to_do", "in_progress", "blocked", "achieved", "abandoned")
FINAL = frozenset({"achieved", "abandoned"})
PRIORITIES = ("low", "medium", "high", "urgent")
LEVELS = ("all", "management_and_shareholders", "founders")


@dataclass(frozen=True)
class Viewer:
    id: uuid.UUID
    management: bool = False  # Président, directeur général, finance, responsable de pôle
    founder: bool = False
    shareholder: bool = False
    departments: frozenset[uuid.UUID] = field(default_factory=frozenset)
    # Aucun accès métier automatique (SPEC §3.2, audit F4) : ses propres objectifs seulement.
    tech_admin: bool = False


@dataclass(frozen=True)
class Objective:
    owner: uuid.UUID
    confidentiality: str
    departments: frozenset[uuid.UUID]


def may_see(viewer: Viewer, objective: Objective) -> bool:
    if viewer.id == objective.owner:
        return True
    if viewer.tech_admin:
        return False
    if objective.confidentiality == "all":
        return True
    if objective.confidentiality == "founders":
        return viewer.founder
    return viewer.management or viewer.founder or viewer.shareholder


def may_create(viewer: Viewer) -> PolicyDecision:
    return allow() if viewer.management else block("La direction crée les objectifs")


def may_see_details(viewer: Viewer, objective: Objective) -> bool:
    return viewer.id == objective.owner or viewer.management or viewer.founder


def may_edit(viewer: Viewer, objective: Objective) -> PolicyDecision:
    if viewer.id == objective.owner or viewer.management:
        return allow()
    return block("Seuls le porteur et la direction modifient")


def may_change_status(current: str, new: str, reason: str | None) -> PolicyDecision:
    if new not in STATUSES:
        return block("Statut inconnu")
    if current in FINAL:
        return block("Un objectif atteint ou abandonné ne change plus")
    if new == current:
        return block("L'objectif a déjà ce statut")
    if new == "abandoned" and not (reason and len(reason.strip()) >= 3):
        return block("Pourquoi obligatoire pour un abandon")
    return allow()


def progress(item_statuses: list[str]) -> Decimal | None:
    """Pourcentage de déclinaisons atteintes (abandonnées écartées), ou None sans déclinaison."""
    counted = [s for s in item_statuses if s != "abandoned"]
    if not counted:
        return None
    done = sum(1 for s in counted if s == "achieved")
    return (Decimal(done) * 100 / len(counted)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
