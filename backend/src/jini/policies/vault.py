"""Coffre-fort documentaire (SPEC §6.F, lot 6) : qui voit, qui ajoute, échéances.

La SPEC demande un niveau de confidentialité par document et des droits par rôle, sans fixer
les niveaux. Choix prudent de l'agent (journal #83), à faire valider par le porteur :
- `all` : toute personne connectée ;
- `management_and_shareholders` : direction, fondateurs et associés ;
- `management` : Président, directeur général, finance et fondateurs ;
- `founders` : fondateurs seulement.
Une **pièce d'identité** (`official_id`, D47) est toujours au niveau `founders`.
Ajouter un document : la finance et le Président, à un niveau qu'ils voient eux-mêmes. Rien ne
s'efface : un document en remplace un autre (nouvelle version), l'ancien reste consultable.
Interface pure ; tests/test_policies_vault.py en est la spécification (D24).
"""

from dataclasses import dataclass
from datetime import date, timedelta

from jini.policies.common import PolicyDecision, allow, block

LEVELS = ("all", "management_and_shareholders", "management", "founders")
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


@dataclass(frozen=True)
class Viewer:
    management: bool = False  # Président, directeur général, finance
    founder: bool = False
    shareholder: bool = False
    manager: bool = False  # ajoute des documents : finance et Président


def may_see(viewer: Viewer, level: str) -> bool:
    if level == "all":
        return True
    if level == "founders":
        return viewer.founder
    if level == "management":
        return viewer.management or viewer.founder
    if level == "management_and_shareholders":
        return viewer.management or viewer.founder or viewer.shareholder
    return False  # niveau inconnu : refus par défaut


def may_add(viewer: Viewer, category: str, level: str) -> PolicyDecision:
    if not viewer.manager:
        return block("La finance et le Président ajoutent les documents")
    if category not in CATEGORIES or level not in LEVELS:
        return block("Catégorie ou niveau inconnu")
    if category == IDENTITY and level != "founders":
        return block("Une pièce d'identité est réservée aux fondateurs")
    if not may_see(viewer, level):
        return block("Niveau au-dessus de vos droits")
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
