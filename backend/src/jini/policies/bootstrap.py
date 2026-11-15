"""Initialisation : qui confirme, qui conteste, quand ses droits prennent effet (ADR-0022, D34).

Les fonctions et qualités créées par l'initialisation n'ouvrent de droit qu'après deux
confirmations, dans Jini, par deux personnes différentes listées dans le fichier :
- une personne nommée **Président** par l'initialisation ;
- une personne qui reçoit la qualité de **fondateur** par l'initialisation.
Une seule **contestation** (motif obligatoire) bloque l'initialisation définitivement.

Comme pour les décisions (ADR-0017), l'administrateur technique n'a aucun rôle dans les
pouvoirs : une personne qui reçoit la fonction `tech_admin` dans le fichier ne confirme ni ne
conteste, même si elle est aussi Président ou fondateur. C'est elle qui exécute la commande
(§5.1 : personne ne valide sa propre opération).

Interface pure ; les tableaux de cas de tests/test_policies_bootstrap.py en sont la
spécification (D24).
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from jini.identity.roles import Capacity, Function
from jini.policies.common import PolicyDecision, allow, block


class RunStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CONTESTED = "contested"


class ReviewOutcome(StrEnum):
    CONFIRMED = "confirmed"
    CONTESTED = "contested"


@dataclass(frozen=True)
class RunMember:
    """Personne listée dans le fichier, avec les fonctions et qualités qu'il lui donne."""

    user_id: uuid.UUID
    functions: frozenset[Function]
    capacities: frozenset[Capacity]


@dataclass(frozen=True)
class Review:
    user_id: uuid.UUID
    outcome: ReviewOutcome


def _reviewers(members: Iterable[RunMember]) -> tuple[frozenset[uuid.UUID], frozenset[uuid.UUID]]:
    """Présidents et fondateurs pouvant confirmer, administrateurs techniques exclus."""
    eligible = [m for m in members if Function.TECH_ADMIN not in m.functions]
    presidents = frozenset(m.user_id for m in eligible if Function.PRESIDENT in m.functions)
    founders = frozenset(m.user_id for m in eligible if Capacity.FOUNDER in m.capacities)
    return presidents, founders


def eligible_reviewers(members: Iterable[RunMember]) -> frozenset[uuid.UUID]:
    """Personnes qui peuvent voir le contenu, confirmer ou contester."""
    presidents, founders = _reviewers(members)
    return presidents | founders


def can_be_confirmed(members: Iterable[RunMember]) -> PolicyDecision:
    """Contrôle du fichier avant l'exécution : la confirmation doit rester possible (§5.1)."""
    presidents, founders = _reviewers(members)
    if not presidents:
        return block("Aucun Président pouvant confirmer (l'administrateur technique est exclu)")
    if not any(founders - {president} for president in presidents):
        return block("Aucun fondateur, autre que le Président, pouvant confirmer")
    return allow(presidents | founders)


def run_status(members: Iterable[RunMember], reviews: Iterable[Review]) -> RunStatus:
    """Contestée dès une contestation ; confirmée par un Président et un fondateur différents."""
    presidents, founders = _reviewers(members)
    eligible = presidents | founders
    valid = [r for r in reviews if r.user_id in eligible]
    if any(r.outcome is ReviewOutcome.CONTESTED for r in valid):
        return RunStatus.CONTESTED
    confirmers = {r.user_id for r in valid if r.outcome is ReviewOutcome.CONFIRMED}
    for president in confirmers & presidents:
        if (confirmers & founders) - {president}:
            return RunStatus.CONFIRMED
    return RunStatus.PENDING


def may_review(
    user_id: uuid.UUID, members: Iterable[RunMember], reviews: Iterable[Review]
) -> PolicyDecision:
    """Confirmer ou contester : Président ou fondateur du fichier, une seule fois, tant que
    l'initialisation est en attente."""
    members, reviews = tuple(members), tuple(reviews)
    presidents, founders = _reviewers(members)
    if user_id not in presidents | founders:
        return block("Seuls le Président et les fondateurs listés dans le fichier se prononcent")
    if any(r.user_id == user_id for r in reviews):
        return block("Votre réponse sur cette initialisation est déjà enregistrée")
    if run_status(members, reviews) is not RunStatus.PENDING:
        return block("Cette initialisation n'attend plus de confirmation")
    return allow({user_id})
