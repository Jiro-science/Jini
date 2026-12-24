"""Circuit des dépenses (SPEC §5.3, D23, RG-04) : qui valide en premier, qui en second.

| Situation | Premier valideur | Second valideur (au-dessus du seuil) |
| Cas normal | Responsable du pôle | Président |
| L'auteur est le responsable du pôle, ou le pôle n'en a pas | Un membre de la finance | Président |
| Le Président est l'auteur ou a déjà validé | (lignes ci-dessus) | Un membre de la finance |

- Les deux valideurs sont toujours deux personnes différentes, toutes deux différentes de
  l'auteur ; personne d'éligible → blocage et alerte, jamais de validation automatique.
- Aucun fondateur dans le circuit (en tant que fondateur).
- Refus : motif obligatoire (RG-11).
- Seuil de double validation : 1 000 000 XAF (ADR-0031) ; réglage vide (None) : toute
  dépense exige la seconde validation (choix prudent, journal #83).

Réglable (porteur, 18/11/2026) : qui valide à chaque étape, combien de personnes, et quelles
étapes ne s'appliquent qu'au-dessus du seuil (`policies.circuits`, réglage `expense` ; les
valeurs par défaut sont celles du tableau ci-dessus).

Interface pure ; tests/test_policies_expenses.py en est la spécification (D24).
"""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from jini.policies import circuits
from jini.policies.common import PolicyDecision, allow, block


class ExpenseStatus(StrEnum):
    SUBMITTED = "submitted"
    # Première validation faite, seconde attendue.
    PARTIALLY_APPROVED = "partially_approved"
    APPROVED = "approved"
    REJECTED = "rejected"
    # Personne d'éligible pour la validation attendue (§5.1).
    BLOCKED = "blocked"
    # Annulée par l'auteur avant la fin de la validation (RG-52).
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class Circuit:
    """Personnes qui exercent les rôles utiles, au moment de l'action."""

    department_heads: frozenset[uuid.UUID]
    finance: frozenset[uuid.UUID]
    presidents: frozenset[uuid.UUID]
    general_managers: frozenset[uuid.UUID] = frozenset()
    founders: frozenset[uuid.UUID] = frozenset()
    rules: circuits.Rules | None = None

    def holders(self) -> dict[str, frozenset[uuid.UUID]]:
        return {
            "department_head": self.department_heads,
            "finance": self.finance,
            "president": self.presidents,
            "general_manager": self.general_managers,
            "founder": self.founders,
        }

    def effective_rules(self) -> circuits.Rules:
        return self.rules or DEFAULT_RULES


# Circuit de la SPEC (§5.3) : responsable du pôle (sinon la finance), puis au-dessus du seuil le
# Président (la finance s'il est impliqué ; sans Président, blocage).
DEFAULT_RULES = circuits.Rules(
    (
        circuits.make_step(("department_head", "finance")),
        circuits.make_step(("president", "finance"), above_threshold=True),
    ),
    skip_conflicted_pool=True,
)


@dataclass(frozen=True)
class Expense:
    author: uuid.UUID
    amount_xaf: Decimal
    # Personnes ayant validé, dans l'ordre ; refusé : True.
    approvals: tuple[uuid.UUID, ...] = ()
    rejected: bool = False
    # Annulée par son auteur (RG-52).
    cancelled: bool = False

    @property
    def closed(self) -> bool:
        """Plus rien à attendre : ni validation, ni justificatif, ni paiement."""
        return self.rejected or self.cancelled


def needs_second(expense: Expense, threshold: Decimal | None) -> bool:
    return threshold is None or expense.amount_xaf > threshold


def first_validators(expense: Expense, circuit: Circuit) -> frozenset[uuid.UUID]:
    rules = circuit.effective_rules()
    return circuits.eligible(rules.steps[0], circuit.holders(), frozenset({expense.author}), rules)


def second_validators(expense: Expense, circuit: Circuit) -> frozenset[uuid.UUID]:
    """Valideurs de l'étape suivante (circuit par défaut : la seconde validation)."""
    rules = circuit.effective_rules()
    involved = frozenset({expense.author, *expense.approvals})
    step = rules.steps[1] if len(rules.steps) > 1 else rules.steps[0]
    return circuits.eligible(step, circuit.holders(), involved, rules) - involved


def expected(
    expense: Expense, circuit: Circuit, threshold: Decimal | None
) -> frozenset[uuid.UUID] | None:
    """Valideurs attendus maintenant ; None si plus rien n'est attendu."""
    if expense.closed:
        return None
    state = circuits.progress(
        circuit.effective_rules(),
        circuit.holders(),
        frozenset({expense.author}),
        expense.approvals,
        needs_second(expense, threshold),
    )
    return None if state.done else state.waiting


def status(expense: Expense, circuit: Circuit, threshold: Decimal | None) -> ExpenseStatus:
    if expense.rejected:
        return ExpenseStatus.REJECTED
    if expense.cancelled:
        return ExpenseStatus.CANCELLED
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
        return block("Aucun valideur éligible : dépense bloquée, alerte envoyée")
    if actor not in waiting:
        return block("Validation réservée au valideur attendu, jamais à l'auteur")
    return allow(waiting)


def may_decide_together(
    actor: uuid.UUID, expense: Expense, circuit: Circuit, threshold: Decimal | None
) -> PolicyDecision:
    """Valider avec d'autres, d'un seul geste (ADR-0062) : la même règle, et jamais une dépense
    qui demande une seconde validation : celle-là se lit une par une."""
    if needs_second(expense, threshold):
        return block("Au-dessus du seuil de double validation : à valider seule")
    return may_decide(actor, expense, circuit, threshold)


def may_withdraw(
    actor: uuid.UUID, expense: Expense, circuit: Circuit, threshold: Decimal | None
) -> PolicyDecision:
    """L'auteur annule sa dépense tant que sa validation n'est pas finie (RG-52), même bloquée ou
    à mi-circuit : ensuite, seule la finance l'annule."""
    if actor != expense.author:
        return block("Seul l'auteur annule sa dépense")
    if expected(expense, circuit, threshold) is None:
        return block("Cette dépense est déjà validée, refusée ou annulée")
    return allow({actor})


# --- Paiement par la finance (SPEC §6.C : « circuit 5.3, puis paiement par la finance ») ---
#
# Statuts de paiement : `to_pay`, `paid`, `cancelled`, et `overdue` pour une dépense à venir dont
# l'échéance est passée sans paiement. Choix prudents en attendant le porteur (journal #83) :
# - personne ne marque payée ni n'annule sa propre dépense (même principe que la validation) ;
# - aucun membre de la finance éligible → blocage et alerte, jamais de paiement automatique ;
# - un paiement ou une annulation est définitif ; une erreur se corrige par écriture liée.


class PaymentStatus(StrEnum):
    TO_PAY = "to_pay"
    # À payer, échéance passée (dépense à venir).
    OVERDUE = "overdue"
    PAID = "paid"
    CANCELLED = "cancelled"
    # Approuvée, mais seule l'autrice ou l'auteur est à la finance : personne pour payer.
    BLOCKED = "blocked"


def payers(expense: Expense, circuit: Circuit) -> frozenset[uuid.UUID]:
    return circuit.finance - {expense.author}


def payment_status(
    expense: Expense,
    circuit: Circuit,
    threshold: Decimal | None,
    settled: str | None,
    due_on: date | None = None,
    today: date | None = None,
) -> PaymentStatus | None:
    """None tant que la dépense n'est pas approuvée ; `settled` : « paid » ou « cancelled »."""
    if status(expense, circuit, threshold) is not ExpenseStatus.APPROVED:
        return None
    if settled is not None:
        return PaymentStatus(settled)
    if not payers(expense, circuit):
        return PaymentStatus.BLOCKED
    if due_on is not None and today is not None and due_on < today:
        return PaymentStatus.OVERDUE
    return PaymentStatus.TO_PAY


def may_settle(
    actor: uuid.UUID,
    expense: Expense,
    circuit: Circuit,
    threshold: Decimal | None,
    settled: str | None,
) -> PolicyDecision:
    """Marquer payée ou annuler : même éligibilité."""
    current = payment_status(expense, circuit, threshold, settled)
    if current is None:
        return block("Dépense pas encore approuvée")
    if current in (PaymentStatus.PAID, PaymentStatus.CANCELLED):  # en retard : payable
        return block("Paiement déjà réglé : une erreur se corrige par une écriture liée")
    if current is PaymentStatus.BLOCKED:
        return block("Aucun membre de la finance éligible : paiement bloqué, alerte envoyée")
    if actor not in payers(expense, circuit):
        return block("Paiement réservé à la finance, jamais à l'auteur de la dépense")
    return allow(payers(expense, circuit))
