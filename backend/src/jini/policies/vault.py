"""Coffre-fort documentaire (SPEC §6.F, lot 6) : qui voit, qui ajoute, échéances.

**Qui voit** (porteur, 18/11/2026 : « les personnes appropriées » ; « les infos personnelles
doivent le rester ») : chaque document a son public, choisi à l'ajout et pré-rempli selon la
catégorie. Il mélange :
- des **rôles** : `all` (toute personne connectée), `president`, `general_manager`, `finance`,
  `department_head`, `employee`, `founder`, `external_shareholder` ;
- des **pôles** (les personnes qui y exercent une fonction) ;
- des **personnes** précises.

Trois sortes de documents (porteur, 18/11/2026 : « les documents sensibles à l'entreprise ne
doivent pas être accessibles à tout le monde ») :
- **document courant de l'entreprise** (RCCM, attestation d'assurance…) : son public, plus les
  fondateurs, qui voient toujours les documents de leur entreprise ; il peut être ouvert à tous ;
- **document sensible de l'entreprise** (statuts, pacte, contrats, autres par défaut) : pareil,
  mais **jamais ouvert à tous ni à l'ensemble des employés** ; seulement des rôles de direction,
  des associés, des pôles ou des personnes précises ;
- **document personnel** : il concerne une personne précise (`concerns`). Il n'est vu que par
  cette personne, par son public et par qui l'a ajouté ; **pas d'office par les fondateurs**, et
  jamais par « tout le monde ». Une pièce d'identité et un contrat de travail sont toujours
  personnels.

Les documents rangés avant ces réglages gardent leur niveau (`all`, `management_and_shareholders`,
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
    "employment_contract",
    "official_id",
    "other",
)
IDENTITY = "official_id"
# Rôles trop larges pour un document sensible ou personnel : tout le monde, tous les employés.
BROAD_ROLES = frozenset({"all", "employee"})
# Sensible par défaut ; RCCM et assurance sont des documents courants (à décocher au besoin).
SENSITIVE_BY_DEFAULT = frozenset(
    {
        "statutes",
        "shareholders_agreement",
        "contract",
        "employment_contract",
        "official_id",
        "other",
    }
)
# Catégories toujours personnelles : elles exigent la personne concernée.
PERSONAL = frozenset({"official_id", "employment_contract"})
MANAGEMENT_ROLES = ("president", "general_manager", "finance")
# Public proposé à l'ajout, selon la catégorie : un clic suffit pour le garder.
SUGGESTED: dict[str, tuple[str, ...]] = {
    "statutes": (*MANAGEMENT_ROLES, "external_shareholder"),
    "shareholders_agreement": (*MANAGEMENT_ROLES, "external_shareholder"),
    "rccm": ("all",),  # document courant
    "contract": MANAGEMENT_ROLES,
    "insurance": ("all",),  # attestation : document courant
    # Personnels : la personne concernée seulement, plus ce que l'on coche.
    "employment_contract": (),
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
    # Personne concernée : document personnel.
    concerns: uuid.UUID | None = None
    sensitive: bool = True


def _level_allows(viewer: Viewer, level: str) -> bool:
    management = bool(viewer.roles & set(MANAGEMENT_ROLES))
    if level == "all":
        return True
    if level == "management":
        return management or viewer.founder
    if level == "management_and_shareholders":
        return management or viewer.founder or "external_shareholder" in viewer.roles
    return viewer.founder  # `founders` ou niveau inconnu : les fondateurs seulement


def _in_audience(viewer: Viewer, audience: Audience, closed: bool) -> bool:
    """`closed` : document personnel ou sensible ; les rôles trop larges n'ouvrent rien."""
    roles = audience.roles - BROAD_ROLES if closed else audience.roles
    return bool(
        "all" in roles
        or viewer.roles & (roles - {"all"})
        or viewer.departments & audience.departments
        or viewer.id in audience.people
    )


def may_see(viewer: Viewer, document: Document) -> bool:
    if "tech_admin" in viewer.roles:
        # Aucun accès métier automatique (SPEC §3.2, audit F4) : ce qu'il a ajouté, ou ce qui le
        # concerne, jamais un document ouvert « à tous ».
        return viewer.id in (document.added_by, document.concerns)
    if document.audience is None:
        # Rangé avant les réglages par public (ADR-0042) : son niveau, ou qui l'a ajouté.
        return viewer.id == document.added_by or _level_allows(viewer, document.level)
    if document.concerns is not None:
        # Personnel : la personne, son public, qui l'a ajouté ; les fondateurs seulement s'ils
        # sont dans le public.
        return viewer.id in (document.concerns, document.added_by) or _in_audience(
            viewer, document.audience, closed=True
        )
    return (
        viewer.founder
        or viewer.id == document.added_by
        or _in_audience(viewer, document.audience, closed=document.sensitive)
    )


def may_add(
    viewer: Viewer,
    category: str,
    roles: Iterable[str],
    concerns: uuid.UUID | None = None,
    sensitive: bool = True,
) -> PolicyDecision:
    roles = set(roles)
    if not viewer.manager:
        return block("La finance et le Président ajoutent les documents")
    if category not in CATEGORIES:
        return block("Catégorie inconnue")
    if any(role not in ROLES for role in roles):
        return block("Rôle inconnu")
    if category in PERSONAL and concerns is None:
        return block("Un document personnel indique la personne concernée")
    if concerns is not None and roles & BROAD_ROLES:
        return block("Un document personnel n'est jamais ouvert à tous ni à tous les employés")
    if sensitive and roles & BROAD_ROLES:
        return block("Un document sensible n'est jamais ouvert à tous ni à tous les employés")
    if not sensitive and (category in PERSONAL or concerns is not None):
        return block("Un document personnel est toujours sensible")
    return allow()


def expiry_status(expires_on: date | None, today: date, alert_days: int) -> str:
    """`none` sans échéance ; `expired` ; `expiring` dans le délai d'alerte ; sinon `valid`."""
    if expires_on is None:
        return "none"
    if expires_on < today:
        return "expired"
    if expires_on <= today + timedelta(days=alert_days):
        return "expiring"
    return "valid"


# --- Tâches sur un document (SPEC §6.H « Actions assignées », #169, porteur 20/12/2026) ---

# `procedure` : lire une procédure ; `information` : prendre connaissance. La signature a son
# propre module (`signatures`) : elle n'est pas une tâche de lecture.
READING_KINDS = ("procedure", "information")
# Relance avant l'échéance (choix prudent en attente du porteur, VERSION-1.md §3).
READING_REMINDER_DAYS = 2


def may_request_reading(
    requester: Viewer,
    headed: frozenset[uuid.UUID],
    document: Document,
    target: Viewer,
) -> PolicyDecision:
    """Président, finance, la personne qui a ajouté le document, et un responsable de pôle pour
    les personnes de ses pôles (`headed`). On ne choisit que quelqu'un qui voit déjà le
    document : la tâche ne donne aucun droit."""
    if not may_see(requester, document):
        return block("Document introuvable")
    if target.id == requester.id:
        return block("On ne se demande pas une lecture à soi-même")
    if not may_see(target, document):
        return block("Cette personne ne voit pas ce document : la tâche ne donne aucun droit")
    if requester.roles & {"president", "finance"} or requester.id == document.added_by:
        return allow()
    if "department_head" in requester.roles and headed & target.departments:
        return allow()
    if "department_head" in requester.roles:
        return block("Un responsable de pôle ne s'adresse qu'aux personnes de son pôle")
    return block("Le Président, la finance, les responsables de pôle et qui a ajouté le document")


def reading_follow_up(due_on: date, today: date, read: bool) -> str | None:
    """`remind` à la personne dans les derniers jours, `overdue` au demandeur une fois
    l'échéance passée ; rien une fois lu."""
    if read:
        return None
    if today > due_on:
        return "overdue"
    if today >= due_on - timedelta(days=READING_REMINDER_DAYS):
        return "remind"
    return None
