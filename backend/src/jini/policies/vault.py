"""Coffre-fort documentaire (SPEC §6.F, lot 6) : qui voit, qui ajoute, échéances.

**Qui voit** (porteur, 18/11/2026 : « les personnes appropriées ») : chaque document a son
public, choisi à l'ajout et pré-rempli selon la catégorie. Il mélange :
- des **rôles** : `all` (toute personne connectée), `president`, `general_manager`, `finance`,
  `department_head`, `employee`, `founder`, `external_shareholder` ;
- des **pôles** (les personnes qui y exercent une fonction) ;
- des **personnes** précises.
Les fondateurs voient toujours tout, et la personne qui a ajouté le document le voit aussi.
Une **pièce d'identité** (`official_id`, D47) ne sort jamais du cercle des fondateurs, quel que
soit le public coché.

Les documents rangés avant ce réglage gardent leur niveau (`all`, `management_and_shareholders`,
`management`, `founders`, ADR-0042).

**Ajouter** : la finance et le Président. Rien ne s'efface : un document en remplace un autre
(nouvelle version), l'ancien reste consultable.
Interface pure ; tests/test_policies_vault.py en est la spécification (D24).
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta

from jini.policies.common import PolicyDecision, allow, block

LEVELS = ("all", "management_and_shareholders", "management", "founders")
ROLES = (
    "all",
    "president",
    "general_manager",
    "finance",
    "department_head",
    "employee",
    "founder",
    "external_shareholder",
)
CATEGORIES = (
    "statutes",
    "shareholders_agreement",
    "rccm",
    "contract",
    "insurance",
    "official_id",
    "other",
)
IDENTITY = "official_id"
MANAGEMENT_ROLES = ("president", "general_manager", "finance")
# Public proposé à l'ajout, selon la catégorie : un clic suffit pour le garder.
SUGGESTED: dict[str, tuple[str, ...]] = {
    "statutes": (*MANAGEMENT_ROLES, "external_shareholder"),
    "shareholders_agreement": (*MANAGEMENT_ROLES, "external_shareholder"),
    "rccm": ("all",),
    "contract": MANAGEMENT_ROLES,
    "insurance": ("all",),
    "official_id": (),
    "other": ("president", "finance"),
}


@dataclass(frozen=True)
class Viewer:
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    roles: frozenset[str] = frozenset()
    departments: frozenset[uuid.UUID] = frozenset()

    @property
    def founder(self) -> bool:
        return "founder" in self.roles

    @property
    def manager(self) -> bool:
        """Ajoute des documents : la finance et le Président."""
        return bool(self.roles & {"president", "finance"})


@dataclass(frozen=True)
class Audience:
    roles: frozenset[str] = frozenset()
    departments: frozenset[uuid.UUID] = frozenset()
    people: frozenset[uuid.UUID] = frozenset()


@dataclass(frozen=True)
class Document:
    category: str
    added_by: uuid.UUID
    # Public choisi ; None : document rangé avant le réglage, vu selon son niveau.
    audience: Audience | None = None
    level: str = "founders"


def _level_allows(viewer: Viewer, level: str) -> bool:
    management = bool(viewer.roles & set(MANAGEMENT_ROLES))
    if level == "all":
        return True
    if level == "management":
        return management
    if level == "management_and_shareholders":
        return management or "external_shareholder" in viewer.roles
    return False  # `founders` ou niveau inconnu : les fondateurs seulement (vus plus haut)


def may_see(viewer: Viewer, document: Document) -> bool:
    if viewer.founder:
        return True
    if document.category == IDENTITY:
        return False  # D47 : fondateurs seulement, même pour qui l'a ajoutée
    if viewer.id == document.added_by:
        return True
    if document.audience is None:
        return _level_allows(viewer, document.level)
    audience = document.audience
    return bool(
        "all" in audience.roles
        or viewer.roles & audience.roles
        or viewer.departments & audience.departments
        or viewer.id in audience.people
    )


def may_add(viewer: Viewer, category: str, roles: Iterable[str]) -> PolicyDecision:
    if not viewer.manager:
        return block("La finance et le Président ajoutent les documents")
    if category not in CATEGORIES:
        return block("Catégorie inconnue")
    if any(role not in ROLES for role in roles):
        return block("Rôle inconnu")
    return allow()


def audience_for(category: str, audience: Audience) -> Audience:
    """Public enregistré : une pièce d'identité reste aux fondateurs (public vide)."""
    return Audience() if category == IDENTITY else audience


def expiry_status(expires_on: date | None, today: date, alert_days: int) -> str:
    """`none` sans échéance ; `expired` ; `expiring` dans le délai d'alerte ; sinon `valid`."""
    if expires_on is None:
        return "none"
    if expires_on < today:
        return "expired"
    if expires_on <= today + timedelta(days=alert_days):
        return "expiring"
    return "valid"
