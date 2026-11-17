"""Prêts à l'entreprise : capital restant dû et remboursements (tableau de cas, D24)."""

from decimal import Decimal

import pytest

from jini.policies.loans import Repayment, may_repay, outstanding

P = Decimal(1_000_000)
PAID = [Repayment("principal", Decimal(300_000)), Repayment("interest", Decimal(50_000))]


def test_only_principal_reduces_what_is_owed() -> None:
    assert outstanding(P, []) == P
    assert outstanding(P, PAID) == Decimal(700_000)


@pytest.mark.parametrize(
    ("new", "allowed"),
    [
        (Repayment("principal", Decimal(700_000)), True),  # solde exact
        (Repayment("principal", Decimal(700_001)), False),  # au-delà du restant dû
        (Repayment("interest", Decimal(900_000)), True),  # les intérêts ne réduisent rien
        (Repayment("principal", Decimal(0)), False),
    ],
)
def test_may_repay(new: Repayment, allowed: bool) -> None:
    decision = may_repay(P, PAID, new)
    assert decision.allowed is allowed
    if not allowed:
        assert decision.reason
