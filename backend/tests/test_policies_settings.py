"""Réglages courants : bornes, types et règles croisées (tableaux de cas, D24)."""

from decimal import Decimal

import pytest

from jini.config import Settings
from jini.policies.settings import CATALOG, consistent, normalize, typed


@pytest.mark.parametrize(
    ("key", "raw", "expected"),
    [
        ("expense_double_validation_xaf", "2 000 000", "2000000"),
        ("expense_double_validation_xaf", "0", "0"),
        ("expense_double_validation_xaf", "-5", None),
        ("expense_double_validation_xaf", "1,5", None),
        ("commitment_lead_days", "15", "15"),
        ("commitment_lead_days", "0", None),
        ("commitment_lead_days", "91", None),
        ("file_max_mb", "101", None),
        ("messaging_teams_created", "0", None),
        ("messaging_channels_created", "1 000", "1000"),
        ("loan_interest_needs_president", "1", "1"),
        ("loan_interest_needs_president", "2", None),
        ("session_max_hours", "48", None),  # hors catalogue : reste dans la configuration
    ],
)
def test_normalize(key: str, raw: str, expected: str | None) -> None:
    assert normalize(key, raw) == expected


def test_types_match_the_configuration() -> None:
    assert typed("expense_double_validation_xaf", "5") == Decimal(5)
    assert typed("commitment_lead_days", "7") == 7
    assert typed("loan_interest_needs_president", "0") is False
    for setting in CATALOG:
        assert setting.key in Settings.model_fields


def test_cross_rules() -> None:
    assert consistent({"report_reminder_days": 7, "report_escalation_days": 14}) is None
    assert consistent({"report_reminder_days": 14, "report_escalation_days": 14})
    assert consistent({"expense_receipt_author_days": 7, "expense_receipt_validator_days": 3})
