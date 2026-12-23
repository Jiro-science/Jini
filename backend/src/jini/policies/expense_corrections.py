"""Correction du montant d'une dépense déjà payée (SPEC §5.3, §6.C, RG-03, ADR-0055).

- Rien ne se modifie : une **écriture liée** porte la différence et son pourquoi.
- **La finance propose, le Président valide** ; refus motivé. L'auteur de la dépense n'agit ni dans
  un sens ni dans l'autre, et personne ne valide ce qu'il a proposé.
- Personne d'éligible pour valider → blocage et alerte, jamais de validation automatique.
- Une correction à la fois ; le montant corrigé ne descend pas sous zéro.
Interface pure ; tests/test_policies_expense_corrections.py en est la spécification.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from jini.policies.common import PolicyDecision, allow, block


class CorrectionStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"
    # Personne d'éligible pour valider (§5.1).
    BLOCKED = "blocked"


@dataclass(frozen=True)
class Correction:
    proposer: uuid.UUID
    difference_xaf: Decimal
    # None tant que rien n'est décidé ; sinon « approved » ou « rejected ».
    decided: str | None = None


def corrected_amount(initial: Decimal, corrections: Iterable[Correction]) -> Decimal:
    return initial + sum(
        (c.difference_xaf for c in corrections if c.decided == "approved"), start=Decimal(0)
    )


def may_propose(
    actor: uuid.UUID,
    author: uuid.UUID,
    finance: frozenset[uuid.UUID],
    settled: str | None,
    corrections: Iterable[Correction],
) -> PolicyDecision:
    if settled != "paid":
        return block("Seule une dépense payée se corrige ainsi ; sinon, refusez-la ou annulez-la")
    if actor not in finance or actor == author:
        return block("Correction proposée par la finance, jamais par l'auteur de la dépense")
    if any(c.decided is None for c in corrections):
        return block("Une correction attend déjà une décision")
    return allow(finance - {author})


def difference(current: Decimal, exact: Decimal) -> Decimal | None:
    """Différence à inscrire pour arriver au montant exact ; None s'il n'y a rien à corriger."""
    return None if exact < 0 or exact == current else exact - current


def validators(
    correction: Correction, author: uuid.UUID, presidents: frozenset[uuid.UUID]
) -> frozenset[uuid.UUID]:
    return presidents - {author, correction.proposer}


def status(
    correction: Correction, author: uuid.UUID, presidents: frozenset[uuid.UUID]
) -> CorrectionStatus:
    if correction.decided is not None:
        return CorrectionStatus(correction.decided)
    if not validators(correction, author, presidents):
        return CorrectionStatus.BLOCKED
    return CorrectionStatus.PROPOSED


def may_decide(
    actor: uuid.UUID, correction: Correction, author: uuid.UUID, presidents: frozenset[uuid.UUID]
) -> PolicyDecision:
    """Valider ou refuser : même éligibilité."""
    if correction.decided is not None:
        return block("Cette correction est déjà décidée")
    eligible = validators(correction, author, presidents)
    if not eligible:
        return block("Aucun valideur éligible : correction bloquée, alerte envoyée")
    if actor not in eligible:
        return block(
            "Validation réservée au Président, ni auteur de la dépense ni de la correction"
        )
    return allow(eligible)
