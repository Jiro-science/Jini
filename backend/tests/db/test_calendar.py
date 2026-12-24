"""Dates pièges (essais du 24/12/2026) : le 29 février, la page des engagements tombait en panne.
Chaque page de lecture répond aussi la nuit du Nouvel An, en fin de mois et un 29 février."""

from datetime import UTC, datetime
from typing import Any

import pytest

from .capital_support import Team
from .login_support import Clock
from .test_expenses import Office, office  # noqa: F401 (décor partagé)
from .test_extreme_inputs import _routes, departments_kept, ids  # noqa: F401 (décor partagé)

DAYS = {
    "Nouvel An à Libreville": datetime(2026, 12, 31, 23, 30, tzinfo=UTC),
    "31 janvier": datetime(2027, 1, 31, 12, tzinfo=UTC),
    "29 février": datetime(2028, 2, 29, 12, tzinfo=UTC),
}


@pytest.mark.parametrize("day", DAYS)
def test_every_page_answers_on_tricky_days(
    departments_kept: None,  # noqa: F811
    application: Any,
    office: Office,  # noqa: F811
    ids: dict[str, str],  # noqa: F811
    clock: Clock,
    day: str,
) -> None:
    team: Team = office.team
    client, csrf = team.as_(team.finance)
    rent = {
        "name": "Loyer",
        "kind": "rent",
        "department_id": ids["department"],
        "category_id": ids["category"],
        "referent_id": ids["person"],
        "amount": "250000",
        "currency": "XAF",
        "periodicity": "monthly",
        "first_due_on": "2026-01-31",
        "rationale": "Bureau",
    }
    created = client.post("/api/commitments", json=rent, headers=csrf)
    assert created.status_code == 201, created.text
    team.clients.clear()  # les sessions ouvertes n'ont pas voyagé
    clock.now = DAYS[day]
    client, _ = team.as_(team.finance)
    broken = []
    for declared in _routes(application):
        if "GET" in declared.methods and "{" not in declared.path:
            status = client.get(declared.path).status_code
            if status == 500 or (status == 401):
                broken.append((declared.path, status))
    assert broken == []
