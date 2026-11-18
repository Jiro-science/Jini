"""Paramètres statutaires : valeurs acceptées pour chaque type (tableau de cas, D24)."""

import pytest

from jini.policies.statutes import BY_KEY, CATALOG, ValueKind, normalize


@pytest.mark.parametrize(
    ("key", "raw", "expected"),
    [
        ("legal_reserve_rate", "10", "10"),
        ("legal_reserve_rate", " 5,5 ", "5.5"),  # virgule française acceptée
        ("legal_reserve_rate", "10.00", "10"),
        ("legal_reserve_rate", "100", "100"),
        ("legal_reserve_rate", "100.01", None),
        ("legal_reserve_rate", "-1", None),
        ("legal_reserve_rate", "dix", None),
        ("preemption_days", "30", "30"),
        ("preemption_days", "0", None),
        ("preemption_days", "3.5", None),
        ("president_term_years", "4", "4"),
        ("inalienability_end", "2030-10-28", "2030-10-28"),
        ("inalienability_end", "28/10/2030", None),
        ("dividend_rule", "pro_rata_shares", "pro_rata_shares"),
        ("dividend_rule", "pro_rata_paid_capital", "pro_rata_paid_capital"),
        ("dividend_rule", "au_hasard", None),
        ("share_categories", "  Actions   non diluables ", "Actions non diluables"),
        ("share_categories", "x", None),
        ("unknown_parameter", "10", None),
    ],
)
def test_normalize(key: str, raw: str, expected: str | None) -> None:
    assert normalize(key, raw) == expected


def test_catalog_keys_are_unique_and_suggestions_valid() -> None:
    assert len(BY_KEY) == len(CATALOG)
    for parameter in CATALOG:
        if parameter.suggestion is not None:
            assert normalize(parameter.key, parameter.suggestion) == parameter.suggestion
        assert (parameter.kind is ValueKind.CHOICE) == bool(parameter.choices)


def test_legal_reserve_is_only_suggested_from_the_statutes() -> None:
    # Statuts du 28/10/2025, art. 27 : 5 % jusqu'au dixième du capital. Une suggestion affichée à
    # la saisie, jamais appliquée : la société saisit la valeur (les statuts vont changer).
    assert BY_KEY["legal_reserve_rate"].suggestion == "5"
    assert BY_KEY["legal_reserve_cap"].suggestion == "10"
