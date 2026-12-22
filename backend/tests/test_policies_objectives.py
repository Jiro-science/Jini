"""Objectifs : confidentialité, droits, statut, avancement (tableaux de cas, D24)."""

import uuid
from decimal import Decimal

import pytest

from jini.policies.objectives import (
    Objective,
    Viewer,
    may_change_status,
    may_create,
    may_edit,
    may_see,
    may_see_details,
    progress,
)

OWNER, POLE = uuid.uuid4(), uuid.uuid4()
EMPLOYEE = Viewer(uuid.uuid4())
MEMBER = Viewer(uuid.uuid4(), departments=frozenset({POLE}))
MANAGER = Viewer(uuid.uuid4(), management=True)
FOUNDER = Viewer(uuid.uuid4(), founder=True)
ASSOCIATE = Viewer(uuid.uuid4(), shareholder=True)


def _objective(level: str) -> Objective:
    return Objective(OWNER, level, frozenset({POLE}))


@pytest.mark.parametrize(
    ("level", "viewer", "seen"),
    [
        ("all", EMPLOYEE, True),
        ("management_and_shareholders", EMPLOYEE, False),
        ("management_and_shareholders", MANAGER, True),
        ("management_and_shareholders", ASSOCIATE, True),
        ("founders", MANAGER, False),
        ("founders", FOUNDER, True),
        ("founders", Viewer(OWNER), True),  # le porteur voit toujours le sien
        # Audit F4 : l'administrateur technique ne voit pas les objectifs des autres.
        ("all", Viewer(uuid.uuid4(), tech_admin=True), False),
        ("all", Viewer(OWNER, tech_admin=True), True),
    ],
)
def test_may_see(level: str, viewer: Viewer, seen: bool) -> None:
    assert may_see(viewer, _objective(level)) is seen


def test_create_and_edit() -> None:
    assert may_create(MANAGER).allowed and not may_create(EMPLOYEE).allowed
    objective = _objective("all")
    assert may_edit(Viewer(OWNER), objective).allowed
    assert may_edit(MANAGER, objective).allowed  # la direction
    # Objectifs par pôle non développés (porteur, 18/11/2026) : le pôle ne donne aucun droit.
    assert not may_edit(MEMBER, objective).allowed
    assert not may_edit(EMPLOYEE, objective).allowed


def test_details_are_for_the_owner_and_management() -> None:
    """Porteur, 18/11/2026 : « l'objectif global, tout le monde le voit ; les détails, non »."""
    objective = _objective("all")
    assert may_see_details(Viewer(OWNER), objective)
    assert may_see_details(MANAGER, objective)
    assert not may_see_details(MEMBER, objective)
    assert not may_see_details(EMPLOYEE, objective)


@pytest.mark.parametrize(
    ("current", "new", "reason", "allowed"),
    [
        ("to_do", "in_progress", None, True),
        ("in_progress", "blocked", None, True),
        ("in_progress", "abandoned", None, False),  # pourquoi obligatoire
        ("in_progress", "abandoned", "Marché fermé", True),
        ("achieved", "in_progress", None, False),
        ("abandoned", "to_do", None, False),
        ("to_do", "to_do", None, False),
        ("to_do", "done", None, False),
    ],
)
def test_status(current: str, new: str, reason: str | None, allowed: bool) -> None:
    assert may_change_status(current, new, reason).allowed is allowed


@pytest.mark.parametrize(
    ("items", "expected"),
    [
        ([], None),
        (["abandoned"], None),
        (["achieved", "to_do"], Decimal(50)),
        (["achieved", "achieved", "abandoned"], Decimal(100)),
        (["achieved", "to_do", "in_progress"], Decimal(33)),
    ],
)
def test_progress(items: list[str], expected: Decimal | None) -> None:
    assert progress(items) == expected
