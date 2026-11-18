"""Coffre-fort documentaire (§6.F) : tableaux de cas de policies.vault."""

from datetime import date

import pytest

from jini.policies.vault import Viewer, expiry_status, may_add, may_see

EMPLOYEE = Viewer()
ASSOCIATE = Viewer(shareholder=True)
FINANCE = Viewer(management=True, manager=True)
FOUNDER = Viewer(founder=True)
PRESIDENT_FOUNDER = Viewer(management=True, founder=True, manager=True)


@pytest.mark.parametrize(
    ("viewer", "level", "seen"),
    [
        (EMPLOYEE, "all", True),
        (EMPLOYEE, "management_and_shareholders", False),
        (ASSOCIATE, "management_and_shareholders", True),
        (ASSOCIATE, "management", False),
        (FINANCE, "management", True),
        (FINANCE, "founders", False),
        (FOUNDER, "management", True),
        (FOUNDER, "founders", True),
        (FOUNDER, "secret", False),  # niveau inconnu : refus par défaut
    ],
)
def test_who_sees_what(viewer: Viewer, level: str, seen: bool) -> None:
    assert may_see(viewer, level) is seen


@pytest.mark.parametrize(
    ("case", "viewer", "category", "level", "allowed"),
    [
        ("la finance ajoute un contrat", FINANCE, "contract", "management", True),
        ("un employé n'ajoute rien", EMPLOYEE, "contract", "all", False),
        ("un fondateur seul n'ajoute pas", FOUNDER, "statutes", "founders", False),
        ("pas au-dessus de ses droits", FINANCE, "contract", "founders", False),
        ("pièce d'identité : fondateurs seulement", PRESIDENT_FOUNDER, "official_id", "all", False),
        ("pièce d'identité au bon niveau", PRESIDENT_FOUNDER, "official_id", "founders", True),
        ("catégorie inconnue", FINANCE, "secret", "all", False),
    ],
)
def test_who_adds(case: str, viewer: Viewer, category: str, level: str, allowed: bool) -> None:
    assert may_add(viewer, category, level).allowed is allowed, case


@pytest.mark.parametrize(
    ("expires_on", "status"),
    [
        (None, "none"),
        (date(2026, 11, 17), "expired"),
        (date(2026, 11, 18), "expiring"),
        (date(2026, 12, 18), "expiring"),
        (date(2026, 12, 19), "valid"),
    ],
)
def test_expiry(expires_on: date | None, status: str) -> None:
    assert expiry_status(expires_on, date(2026, 11, 18), 30) == status
