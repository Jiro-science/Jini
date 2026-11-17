"""Paiement des dépenses par la finance (SPEC §6.C) : tableaux de cas (D24)."""

import uuid
from decimal import Decimal

import pytest

from jini.policies.expenses import (
    Circuit,
    Expense,
    PaymentStatus,
    may_settle,
    payment_status,
)

HEAD, FIN, FIN2, PRES, EMP = (uuid.uuid4() for _ in range(5))
FULL = Circuit(frozenset({HEAD}), frozenset({FIN, FIN2}), frozenset({PRES}))
ONE_FIN = Circuit(frozenset({HEAD}), frozenset({FIN}), frozenset({PRES}))
T = Decimal(100_000)
SMALL = Decimal(50_000)

APPROVED = Expense(EMP, SMALL, approvals=(HEAD,))
WAITING = Expense(EMP, SMALL)
REJECTED = Expense(EMP, SMALL, rejected=True)
# Avancée par le seul membre de la finance, approuvée par le responsable de pôle.
OWN = Expense(FIN, SMALL, approvals=(HEAD,))


@pytest.mark.parametrize(
    ("expense", "circuit", "settled", "expected"),
    [
        (WAITING, FULL, None, None),  # pas approuvée : aucun statut de paiement
        (REJECTED, FULL, None, None),
        (APPROVED, FULL, None, PaymentStatus.TO_PAY),
        (APPROVED, FULL, "paid", PaymentStatus.PAID),
        (APPROVED, FULL, "cancelled", PaymentStatus.CANCELLED),
        (OWN, ONE_FIN, None, PaymentStatus.BLOCKED),  # personne d'autre pour payer
        (OWN, FULL, None, PaymentStatus.TO_PAY),  # l'autre membre de la finance paiera
    ],
)
def test_payment_status(
    expense: Expense, circuit: Circuit, settled: str | None, expected: PaymentStatus | None
) -> None:
    assert payment_status(expense, circuit, T, settled) == expected


@pytest.mark.parametrize(
    ("actor", "expense", "circuit", "settled", "allowed"),
    [
        (FIN, APPROVED, FULL, None, True),
        (FIN2, APPROVED, FULL, None, True),
        (HEAD, APPROVED, FULL, None, False),  # pas à la finance
        (PRES, APPROVED, FULL, None, False),
        (EMP, APPROVED, FULL, None, False),  # l'auteur
        (FIN, WAITING, FULL, None, False),  # pas encore approuvée
        (FIN, REJECTED, FULL, None, False),
        (FIN, APPROVED, FULL, "paid", False),  # déjà payée
        (FIN, APPROVED, FULL, "cancelled", False),  # déjà annulée
        (FIN, OWN, FULL, None, False),  # sa propre dépense
        (FIN2, OWN, FULL, None, True),
        (FIN, OWN, ONE_FIN, None, False),  # personne d'éligible : blocage
    ],
)
def test_may_settle(
    actor: uuid.UUID, expense: Expense, circuit: Circuit, settled: str | None, allowed: bool
) -> None:
    decision = may_settle(actor, expense, circuit, T, settled)
    assert decision.allowed is allowed
    if not allowed:
        assert decision.reason


def test_blocked_payment_names_nobody() -> None:
    decision = may_settle(FIN, OWN, ONE_FIN, T, None)
    assert decision.eligible == frozenset()
