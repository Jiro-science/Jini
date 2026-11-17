"""Circuit des dépenses (SPEC §5.3, D23, RG-04) : qui valide en premier, qui en second.

| Situation | Premier valideur | Second valideur (au-dessus du seuil) |
| Cas normal | Responsable du pôle | Président |
| L'auteur est le responsable du pôle, ou le pôle n'en a pas | Un membre de la finance | Président |
| Le Président est l'auteur ou a déjà validé | (lignes ci-dessus) | Un membre de la finance |

- Les deux valideurs sont toujours deux personnes différentes, toutes deux différentes de
  l'auteur ; personne d'éligible → blocage et alerte, jamais de validation automatique.
- Aucun fondateur dans le circuit (en tant que fondateur).
- Refus : motif obligatoire (RG-11).
- Seuil de double validation : réglage [À DÉFINIR] ; tant qu'il n'est pas fixé (None), toute
  dépense exige la seconde validation (choix prudent, journal #83).

Interface pure ; tests/test_policies_expenses.py en est la spécification (D24).
"""

import uuid
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from jini.policies.common import PolicyDecision, allow, block


class ExpenseStatus(StrEnum):
    SUBMITTED = "submitted"
    # Première validation faite, seconde attendue.
    PARTIALLY_APPROVED = "partially_approved"
    APPROVED = "approved"
    REJECTED = "rejected"
    # Personne d'éligible pour la validation attendue (§5.1).
    BLOCKED = "blocked"


@dataclass(frozen=True)
class Circuit:
    """Personnes qui exercent les rôles utiles, au moment de l'action."""

    department_heads: frozenset[uuid.UUID]
    finance: frozenset[uuid.UUID]
    presidents: frozenset[uuid.UUID]


@dataclass(frozen=True)
class Expense:
    author: uuid.UUID
    amount_xaf: Decimal
    # Personnes ayant validé, dans l'ordre ; refusé : True.
    approvals: tuple[uuid.UUID, ...] = ()
    rejected: bool = False


def needs_second(expense: Expense, threshold: Decimal | None) -> bool:
    return threshold is None or expense.amount_xaf > threshold


def first_validators(expense: Expense, circuit: Circuit) -> frozenset[uuid.UUID]:
    heads = circuit.department_heads - {expense.author}
    if heads and expense.author not in circuit.department_heads:
        return heads
    return circuit.finance - {expense.author}


def second_validators(expense: Expense, circuit: Circuit) -> frozenset[uuid.UUID]:
    excluded = {expense.author, *expense.approvals}
    president_involved = bool(circuit.presidents & excluded)
    pool = circuit.finance if president_involved else circuit.presidents
    return frozenset(pool - excluded)


def expected(
    expense: Expense, circuit: Circuit, threshold: Decimal | None
) -> frozenset[uuid.UUID] | None:
    """Valideurs attendus maintenant ; None si plus rien n'est attendu."""
    if expense.rejected:
        return None
    if not expense.approvals:
        return first_validators(expense, circuit)
    if len(expense.approvals) == 1 and needs_second(expense, threshold):
        return second_validators(expense, circuit)
    return None


def status(expense: Expense, circuit: Circuit, threshold: Decimal | None) -> ExpenseStatus:
    if expense.rejected:
        return ExpenseStatus.REJECTED
    waiting = expected(expense, circuit, threshold)
    if waiting is None:
        return ExpenseStatus.APPROVED
    if not waiting:
        return ExpenseStatus.BLOCKED
    return ExpenseStatus.PARTIALLY_APPROVED if expense.approvals else ExpenseStatus.SUBMITTED


def may_decide(
    actor: uuid.UUID, expense: Expense, circuit: Circuit, threshold: Decimal | None
) -> PolicyDecision:
    """Valider ou refuser : même éligibilité."""
    waiting = expected(expense, circuit, threshold)
    if waiting is None:
        return block("Cette dépense n'attend plus de validation")
    if not waiting:
        return block("Aucun valideur éligible : dépense bloquée, alerte envoyée")
    if actor not in waiting:
        return block("Validation réservée au valideur attendu, jamais à l'auteur")
    return allow(waiting)
