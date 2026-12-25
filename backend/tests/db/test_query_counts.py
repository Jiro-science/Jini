"""Nombre de requêtes à la base (démo du 24/12/2026) : une page lente l'est presque toujours parce
qu'elle interroge la base une fois par ligne. Lire plus de lignes ne doit pas en coûter plus."""

from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import Engine, event

from jini.http.route_check import iter_api_routes
from jini.identity.permissions import PUBLIC_PERMISSION

from .test_expenses import Office, office  # noqa: F401 (décor partagé)
from .test_extreme_inputs import (  # noqa: F401 (décor partagé)
    DECISION,
    SKIPPED,
    departments_kept,
    ids,
)

LOAN = {"lender_kind": "third_party", "lender_name": "Banque", "amount": "100000"}


@pytest.fixture
def queries() -> Iterator[list[str]]:
    seen: list[str] = []

    def count(_c: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        seen.append(statement)

    event.listen(Engine, "before_cursor_execute", count)
    yield seen
    event.remove(Engine, "before_cursor_execute", count)


def test_more_rows_do_not_cost_more_queries(
    departments_kept: None,  # noqa: F811
    application: Any,
    office: Office,  # noqa: F811
    ids: dict[str, str],  # noqa: F811
    queries: list[str],
    app_engine: Engine,
) -> None:
    team = office.team
    client, _ = team.as_(team.president)

    def post(sub: str, path: str, **body: Any) -> str:
        poster, csrf = team.as_(sub)
        response = poster.post(f"/api{path}", json=body, headers=csrf)
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    def add(n: int) -> None:
        """Un peu de tout, par des pôles et des personnes différents."""
        why = {"rationale": f"Essai {n}"}
        spent = post(
            team.finance,
            "/expenses",
            department_id=ids["department"],
            category_id=ids["category"],
            amount="1000",
            currency="XAF",
            spent_on="2026-11-10",
            description=f"Essai {n}",
            paid_by="company",
            **why,
        )
        approver, csrf = team.as_(office.head)
        approver.post(f"/api/expenses/{spent}/approve", headers=csrf)
        payee = post(
            team.finance,
            "/expense-payees",
            name=f"Essai {n}",
            kind="company",
            payout={"kind": "bank", "holder": "Essai", "rib": f"GA2140003000012345678{n:02}"},
        )
        requester, csrf = team.as_(team.finance)
        asked = requester.post(
            "/api/expense-requests",
            json={
                "department_id": ids["department"],
                "category_id": ids["category"],
                "description": f"Essai {n}",
                "amount": "1000",
                "wanted_on": "2027-12-01",
                "funding": "company",
                "payee_id": payee,
                **why,
            },
            headers=csrf,
        )
        assert asked.status_code == 201, asked.text
        approver, csrf = team.as_(office.head)
        request = asked.json()["requests"][0]["id"]
        granted = approver.post(f"/api/expense-requests/{request}/approve", headers=csrf, json={})
        assert granted.status_code == 200, granted.text
        post(team.finance, "/decisions", **{**DECISION, "title": f"Essai {n}"})
        post(team.finance, "/objectives", title=f"Essai {n}", **why)
        post(
            team.finance,
            "/partners",
            name=f"Essai {n}",
            reason="Essai",
            referent_id=ids["president"],
        )
        post(team.finance, "/loans", granted_on="2026-11-01", **LOAN, **why)
        channel = post(team.president, "/messaging/teams", name=f"Essai {n}")
        group = post(team.finance, "/messaging/groups", people=[ids["person"], ids["president"]])
        for talk in (channel, group):
            sender = team.president if talk == channel else team.finance
            post(sender, f"/messaging/conversations/{talk}/messages", body=f"Bonjour {n}")

    def cost() -> dict[str, int]:
        result = {}
        for declared in iter_api_routes(application):
            path = declared.path
            if "GET" not in declared.methods or "{" in path or path in SKIPPED:
                continue
            if declared.permission in (None, PUBLIC_PERMISSION):
                continue
            queries.clear()
            if client.get(path).status_code == 200:
                result[path] = len(queries)
        return result

    ids["president"] = team.user_id(app_engine, team.president)
    add(0)
    cost()  # la première visite crée les équipes
    before = cost()
    for n in range(1, 4):
        add(n)
    after = cost()
    assert len(before) > 40
    assert {p: (n, after[p]) for p, n in before.items() if after[p] > n} == {}
