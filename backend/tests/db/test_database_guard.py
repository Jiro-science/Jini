"""Garde-fou : les tests refusent toute base qui n'est pas une base de test (#57)."""

import pytest

from .guard import NotATestDatabaseError, check_test_database


def test_test_database_accepted() -> None:
    check_test_database(name="jini_test", marker="on")


@pytest.mark.parametrize(
    ("name", "marker"),
    [
        ("jini", "on"),  # base de la pile, même marquée
        ("jini_test", None),  # bon nom, mais marqueur absent
        ("jini_test", ""),
        ("jini_test", "off"),
        ("jini", None),
        ("jini_testing", "on"),  # le nom doit finir par « _test »
    ],
)
def test_non_test_database_refused(name: str, marker: str | None) -> None:
    with pytest.raises(NotATestDatabaseError):
        check_test_database(name=name, marker=marker)
