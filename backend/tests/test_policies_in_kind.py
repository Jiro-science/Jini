"""Valorisation des apports en nature selon la méthode statutaire (tableau de cas, D24)."""

import pytest

from jini.policies.in_kind import may_value


@pytest.mark.parametrize(
    ("method", "decision", "files", "allowed"),
    [
        (None, True, 1, False),  # méthode non définie : bloqué
        ("unknown", True, 1, False),
        ("unanimous_agreement", True, 0, True),
        ("unanimous_agreement", None, 3, False),  # un justificatif ne remplace pas l'accord
        ("unanimous_agreement", False, 0, False),  # décision pas encore effective
        ("contribution_auditor", None, 1, True),
        ("contribution_auditor", None, 0, False),
        ("independent_expert", None, 1, True),
        ("invoice_or_quote", None, 0, False),
    ],
)
def test_may_value(method: str | None, decision: bool | None, files: int, allowed: bool) -> None:
    result = may_value(method, decision, files)
    assert result.allowed is allowed
    if not allowed:
        assert result.reason
