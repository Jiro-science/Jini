"""Décision d'une politique (D24) : autorisé, valideurs éligibles, ou bloqué avec motif.

Principe commun §5.1 (définitif) : personne ne valide sa propre opération ; deux validations
viennent de deux personnes différentes de l'auteur ; personne d'éligible → blocage et alerte,
jamais de validation automatique.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    eligible: frozenset[uuid.UUID] = field(default_factory=frozenset)
    reason: str | None = None


def allow(eligible: Iterable[uuid.UUID] = ()) -> PolicyDecision:
    return PolicyDecision(True, frozenset(eligible))


def block(reason: str) -> PolicyDecision:
    return PolicyDecision(False, frozenset(), reason)
