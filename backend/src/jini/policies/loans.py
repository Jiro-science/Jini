"""Prêts à l'entreprise (SPEC §6.B, porteur 17/11/2026 : associés et tiers) : capital restant dû.

- Prêteur : un associé (compte courant, RG-38) ou un tiers ; toujours vers l'entreprise.
- Remboursements de capital et d'intérêts distingués ; seul le capital réduit le restant dû.
- Un remboursement de capital au-delà du restant dû est refusé (jamais de solde négatif).
- Le taux d'intérêt est gardé tel que convenu ; aucun intérêt n'est calculé par Jini tant que la
  règle (simple ou composée, base) n'est pas fixée (question au porteur, journal #83).
Interface pure ; tests/test_policies_loans.py en est la spécification.
"""

from dataclasses import dataclass
from decimal import Decimal

from jini.policies.common import PolicyDecision, allow, block


@dataclass(frozen=True)
class Repayment:
    kind: str  # "principal" ou "interest"
    amount_xaf: Decimal


def outstanding(principal_xaf: Decimal, repayments: list[Repayment]) -> Decimal:
    repaid = sum((r.amount_xaf for r in repayments if r.kind == "principal"), Decimal(0))
    return principal_xaf - repaid


def may_repay(
    principal_xaf: Decimal, repayments: list[Repayment], new: Repayment
) -> PolicyDecision:
    if new.amount_xaf <= 0:
        return block("Montant positif attendu")
    if new.kind == "principal" and new.amount_xaf > outstanding(principal_xaf, repayments):
        return block("Remboursement supérieur au capital restant dû")
    return allow()


def may_review_interest(
    actor: object, proposer: object, presidents: frozenset[object], reviewed: bool
) -> PolicyDecision:
    """Valider une méthode d'intérêts : le Président, jamais l'auteur, une seule fois (§5.1)."""
    if reviewed:
        return block("Cette méthode a déjà été examinée")
    eligible = presidents - {proposer}
    if not eligible:
        return block("Aucun Président éligible : méthode bloquée")
    if actor not in eligible:
        return block("Validation réservée au Président, jamais l'auteur")
    return allow()
