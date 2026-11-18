"""Cessions : libres sauf ce que les statuts prévoient (tableau de cas, D24)."""

from datetime import date

import pytest

from jini.policies.transfers import Rules, Transfer, may_transfer

ON = date(2027, 3, 1)


def _t(buyer: bool = True, decision: bool | None = None, files: int = 0) -> Transfer:
    return Transfer(ON, buyer, decision, files)


@pytest.mark.parametrize(
    ("rules", "transfer", "allowed"),
    [
        (Rules(), _t(), True),  # cession libre (porteur, 18/11/2026)
        (Rules(), _t(buyer=False), True),  # tiers : libre tant que rien n'est prévu
        (Rules(between="free"), _t(), True),
        (Rules(between="approval"), _t(), False),
        (Rules(between="approval"), _t(decision=True), True),
        (Rules(between="approval"), _t(decision=False), False),  # décision pas effective
        (Rules(inalienability_end=date(2030, 10, 28)), _t(), False),
        (Rules(inalienability_end=date(2030, 10, 28)), _t(decision=True), True),
        (Rules(inalienability_end=date(2026, 1, 1)), _t(), True),  # période passée
        (Rules(third_party_majority="75"), _t(buyer=False), False),
        (Rules(third_party_majority="75"), _t(), True),  # entre actionnaires : libre
        (Rules(pact="required"), _t(buyer=False), False),
        (Rules(pact="required"), _t(buyer=False, files=1), True),
        (Rules(pact="required"), _t(), True),  # déjà actionnaire : déjà au pacte
    ],
)
def test_may_transfer(rules: Rules, transfer: Transfer, allowed: bool) -> None:
    decision = may_transfer(rules, transfer)
    assert decision.allowed is allowed
    if not allowed:
        assert decision.reason
