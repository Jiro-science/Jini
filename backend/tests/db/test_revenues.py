"""Recettes (SPEC §6.C) : saisie par la finance, lecture réservée, corrections liées, ajout seul."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.dates import local_day

from .capital_support import Team, _code

# Mois courant : toujours ouvert, quelle que soit la date du passage (clôture §4.5).
MONTH = local_day(datetime.now(UTC)).strftime("%Y-%m")


@pytest.fixture
def clean_revenues(team: Team, migrator_engine: Engine) -> Iterator[Team]:
    def wipe() -> None:
        with migrator_engine.begin() as c:
            c.execute(text("DELETE FROM jini.revenues WHERE corrects_id IS NOT NULL"))
            c.execute(text("DELETE FROM jini.revenues"))

    wipe()
    yield team
    wipe()


def _record(team: Team, sub: str, **extra: Any) -> Any:
    client, csrf = team.as_(sub)
    body = {
        "period": MONTH,
        "category": "sales",
        "amount": "4500000",
        "currency": "XAF",
        "description": "Chiffre d'affaires d'octobre",
    }
    return client.post("/api/revenues", json={**body, **extra}, headers=csrf)


def test_revenues_require_a_session(client: TestClient) -> None:
    assert client.get("/api/revenues").status_code == 401


def test_finance_records_and_others_read(clean_revenues: Team) -> None:
    team = clean_revenues
    assert _record(team, team.finance).status_code == 201
    assert (
        _record(
            team, team.finance, category="funding_round", amount="1000", currency="EUR"
        ).status_code
        == 201
    )
    for sub in (team.president, team.founder):
        assert _record(team, sub).status_code == 403
    for sub in (team.associate, team.employee):
        client, _ = team.as_(sub)
        assert client.get("/api/revenues").status_code == 403
    client, _ = team.as_(team.founder)
    view = client.get("/api/revenues").json()
    assert len(view["revenues"]) == 2
    october = view["months"][0]
    assert october["period"] == f"{MONTH}-01"
    assert october["sales_xaf"] == "4500000"
    assert october["funding_round_xaf"] == "655957"  # 1 000 EUR au taux fixe


def test_rules(clean_revenues: Team) -> None:
    team = clean_revenues
    assert _code(_record(team, team.finance, period="2099-01")) == "revenue_in_future"
    assert _code(_record(team, team.finance, amount="-10")) == "amount_invalid"
    assert _code(_record(team, team.finance, amount="0.4")) == "amount_centimes"
    assert _record(team, team.finance, period="2026-13").status_code == 422
    assert _record(team, team.finance, description=" ").status_code == 422


def test_correction_is_a_linked_entry(clean_revenues: Team) -> None:
    team = clean_revenues
    original = _record(team, team.finance).json()["id"]
    fix = _record(
        team,
        team.finance,
        period="2026-01",
        amount="-500000",
        description="Doublon d'une facture déjà comptée",
        corrects_id=original,
    )
    assert fix.status_code == 201
    # La correction porte sur le mois de la recette corrigée (ouvert).
    assert fix.json()["period"] == f"{MONTH}-01"
    client, _ = team.as_(team.finance)
    assert client.get("/api/revenues").json()["months"][0]["sales_xaf"] == "4000000"


def _correct(team: Team, original: str, amount: str, **extra: Any) -> Any:
    return _record(
        team,
        team.finance,
        amount=amount,
        description="Correction",
        corrects_id=original,
        **extra,
    )


def test_a_correction_keeps_the_category_of_the_original(clean_revenues: Team) -> None:
    team = clean_revenues
    original = _record(team, team.finance, amount="100000").json()["id"]
    moved = _correct(team, original, "-20000", category="other")
    assert moved.status_code == 422 and _code(moved) == "revenue_category_fixed"
    first = _correct(team, original, "-20000")
    assert first.status_code == 201
    # Une correction de correction aussi : la catégorie est celle de la recette d'origine.
    chained = _correct(team, first.json()["id"], "-1", category="funding_round")
    assert chained.status_code == 422 and _code(chained) == "revenue_category_fixed"
    # Changer de catégorie : corriger jusqu'à zéro, puis saisir une nouvelle recette.
    assert _correct(team, original, "-80000").status_code == 201
    assert _record(team, team.finance, amount="100000", category="other").status_code == 201
    client, _ = team.as_(team.finance)
    month = client.get("/api/revenues").json()["months"][0]
    assert (month["sales_xaf"], month["other_xaf"]) == ("0", "100000")


def test_corrections_never_go_below_zero(clean_revenues: Team) -> None:
    team = clean_revenues
    original = _record(team, team.finance, amount="100.55", currency="EUR").json()["id"]
    over = _correct(team, original, "-65957")
    assert _code(over) == "revenue_below_zero"
    assert "65 956 XAF" in over.json()["detail"]["message"]
    # Plusieurs corrections successives : c'est ce qui reste qui compte.
    first = _correct(team, original, "-60000")
    assert first.status_code == 201
    assert _code(_correct(team, original, "-5957")) == "revenue_below_zero"
    # Corriger une correction ne contourne pas la règle.
    assert _code(_correct(team, first.json()["id"], "-5957")) == "revenue_below_zero"
    assert _correct(team, original, "-5956").status_code == 201  # à zéro pile
    assert _code(_correct(team, original, "-1")) == "revenue_below_zero"
    assert _correct(team, original, "1000").status_code == 201  # à la hausse
    assert _correct(team, original, "-1000").status_code == 201


def test_simultaneous_corrections_cannot_both_pass(clean_revenues: Team) -> None:
    team = clean_revenues
    original = _record(team, team.finance, amount="1000").json()["id"]
    with ThreadPoolExecutor(4) as pool:
        codes = [
            r.status_code for r in pool.map(lambda _: _correct(team, original, "-700"), range(4))
        ]
    assert sorted(codes) == [201, 422, 422, 422]


def test_append_only(clean_revenues: Team, app_engine: Engine) -> None:
    _record(clean_revenues, clean_revenues.finance)  # une ligne à protéger
    with app_engine.connect() as c:
        for statement in ("UPDATE jini.revenues SET amount_xaf = 1", "DELETE FROM jini.revenues"):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(statement))
            c.rollback()
