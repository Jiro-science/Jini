"""Droits des rôles en données (porteur, 18/11/2026) : tableaux de cas de policies.role_rights."""

import pytest

from jini.identity.permissions import ROLE_PERMISSIONS, Permission
from jini.identity.roles import Capacity, Function
from jini.policies.role_rights import RightChange, apply, may_change, net


@pytest.mark.parametrize(
    ("case", "change", "allowed"),
    [
        (
            "le directeur général reçoit la lecture du capital",
            RightChange("general_manager", "capital.read", True),
            True,
        ),
        (
            "l'administrateur technique, jamais",
            RightChange("tech_admin", "capital.read", True),
            False,
        ),
        ("rôle inconnu", RightChange("ami", "capital.read", True), False),
        ("droit inconnu", RightChange("finance", "tout.voir", True), False),
        ("droit de base, toujours présent", RightChange("employee", "vault.use", False), False),
        (
            "le Président garde le registre des décisions",
            RightChange("president", "decisions.record", False),
            False,
        ),
        (
            "les fondateurs gardent la lecture des décisions",
            RightChange("founder", "decisions.read", False),
            False,
        ),
        (
            "les RIB ne s'ouvrent jamais à un autre rôle",
            RightChange("founder", "payout.read", True),
            False,
        ),
        (
            "la masse salariale ne s'ouvre jamais à un employé",
            RightChange("employee", "payroll.mass_read", True),
            False,
        ),
        (
            "ni à un responsable de pôle",
            RightChange("department_head", "payroll.mass_read", True),
            False,
        ),
        (
            "retirer l'export aux fondateurs est possible",
            RightChange("founder", "capital.export", False),
            True,
        ),
    ],
)
def test_which_changes_are_allowed(case: str, change: RightChange, allowed: bool) -> None:
    assert may_change(change).allowed is allowed, case


def test_the_last_change_wins_and_invalid_ones_never_apply() -> None:
    changes = [
        RightChange("general_manager", "capital.read", True),
        RightChange("general_manager", "capital.read", False),
        RightChange("general_manager", "loans.read", True),
        RightChange("tech_admin", "capital.read", True),
    ]
    assert net(changes) == {
        "general_manager": (frozenset({"loans.read"}), frozenset({"capital.read"}))
    }


def test_apply_adds_and_removes_but_never_for_the_tech_admin() -> None:
    adjustments = {
        "general_manager": (frozenset({"capital.read"}), frozenset({"expenses.validate"})),
        "tech_admin": (frozenset({"capital.read"}), frozenset()),
    }
    manager = apply(ROLE_PERMISSIONS[Function.GENERAL_MANAGER], "general_manager", adjustments)
    assert Permission.CAPITAL_READ in manager
    assert Permission.EXPENSES_VALIDATE not in manager
    admin = apply(ROLE_PERMISSIONS[Function.TECH_ADMIN], "tech_admin", adjustments)
    assert Permission.CAPITAL_READ not in admin
    founder = apply(ROLE_PERMISSIONS[Capacity.FOUNDER], "founder", adjustments)
    assert founder == ROLE_PERMISSIONS[Capacity.FOUNDER]  # sans changement


def test_the_payroll_mass_goes_to_the_roles_chosen_by_the_owner() -> None:
    """Porteur, 20/12/2026 : fondateurs, associés, Président et finance ; personne d'autre."""
    holders = {
        role for role, rights in ROLE_PERMISSIONS.items() if Permission.PAYROLL_MASS_READ in rights
    }
    assert holders == {
        Capacity.FOUNDER,
        Capacity.EXTERNAL_SHAREHOLDER,
        Function.PRESIDENT,
        Function.FINANCE,
    }
