"""Patrimoine : qui gère, statut d'une fiche, changements d'état (tableaux de cas, D24)."""

import uuid

import pytest

from jini.policies.assets import (
    Actor,
    AssetStatus,
    may_change_state,
    may_confirm,
    may_declare,
    may_manage,
    status,
)

POLE, OTHER = uuid.uuid4(), uuid.uuid4()
FINANCE = Actor(uuid.uuid4(), central=True)
HEAD = Actor(uuid.uuid4(), heads=frozenset({POLE}))
EMPLOYEE = Actor(uuid.uuid4())


@pytest.mark.parametrize(
    ("mode", "actor", "department", "declare", "manage"),
    [
        ("finance_president", FINANCE, None, True, True),
        ("finance_president", HEAD, POLE, False, False),
        ("finance_president", EMPLOYEE, POLE, False, False),
        ("department_heads", HEAD, POLE, True, True),
        ("department_heads", HEAD, OTHER, False, False),  # pas son pôle
        ("department_heads", EMPLOYEE, POLE, False, False),
        ("everyone_declares", EMPLOYEE, POLE, True, False),  # déclare, ne gère pas
        ("everyone_declares", HEAD, POLE, True, True),
    ],
)
def test_who_declares_and_manages(
    mode: str, actor: Actor, department: uuid.UUID | None, declare: bool, manage: bool
) -> None:
    assert may_declare(mode, actor, department).allowed is declare
    assert may_manage(mode, actor, department).allowed is manage


@pytest.mark.parametrize(
    ("origin", "kwargs", "expected"),
    [
        ("purchase", {"expense": "pending_department"}, AssetStatus.PENDING),
        ("purchase", {"expense": "approved"}, AssetStatus.CONFIRMED),  # validé avec l'achat
        ("purchase", {"expense": "rejected"}, AssetStatus.CANCELLED),
        ("in_kind_contribution", {"movement": "validated"}, AssetStatus.PENDING),
        ("in_kind_contribution", {"movement": "effective"}, AssetStatus.CONFIRMED),
        ("in_kind_contribution", {"movement": "cancelled"}, AssetStatus.CANCELLED),
        ("donation", {"declared_by_manager": True}, AssetStatus.CONFIRMED),
        ("donation", {}, AssetStatus.PENDING),
        ("donation", {"confirmed": True}, AssetStatus.CONFIRMED),
    ],
)
def test_status(origin: str, kwargs: dict[str, object], expected: AssetStatus) -> None:
    assert status(origin, **kwargs) is expected  # type: ignore[arg-type]


def test_confirm_a_declared_donation() -> None:
    pending = AssetStatus.PENDING
    assert may_confirm(FINANCE, EMPLOYEE.id, "donation", pending).allowed
    assert not may_confirm(FINANCE, FINANCE.id, "donation", pending).allowed  # sa déclaration
    assert not may_confirm(HEAD, EMPLOYEE.id, "donation", pending).allowed
    assert not may_confirm(FINANCE, EMPLOYEE.id, "purchase", pending).allowed
    assert not may_confirm(FINANCE, EMPLOYEE.id, "donation", AssetStatus.CONFIRMED).allowed


@pytest.mark.parametrize(
    ("current", "new", "reason", "allowed"),
    [
        ("new", "good", None, True),
        ("good", "needs_repair", None, True),
        ("good", "out_of_service", None, False),  # pourquoi obligatoire
        ("good", "out_of_service", "Écran cassé", True),
        ("good", "sold", "Vendu au personnel", True),
        ("sold", "good", "Erreur", False),  # définitif
        ("good", "good", None, False),
        ("good", "lost", "Perdu", False),
    ],
)
def test_state_changes(current: str, new: str, reason: str | None, allowed: bool) -> None:
    assert may_change_state(current, new, reason).allowed is allowed
