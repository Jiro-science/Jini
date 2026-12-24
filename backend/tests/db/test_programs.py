"""Programmes d'investissement et levées (SPEC §6.B, RG-07, RG-08) : décision effective exigée,
prix applicable à la souscription, argent levé par programme, périmètre, ajout seul."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.capital.service import make_effective, objection_period

from .capital_support import Team, _act, _code, _propose, _register, _subscription


def _post(team: Team, sub: str, path: str, body: Any) -> Any:
    client, csrf = team.as_(sub)
    return client.post(path, json=body, headers=csrf)


def _decision(team: Team, sub: str) -> str:
    body = {
        "decided_on": "2026-11-01",
        "title": "Prix de la phase 1",
        "summary": "Assemblée : prix de l'action fixé pour la phase 1",
    }
    response = _post(team, sub, "/api/decisions", body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


PROGRAM = {
    "name": "Application TaxiPay",
    "rationale": "Développer l'application",
    "phases": [
        {"name": "Phase 1", "rationale": "Première version"},
        {"name": "Phase 2", "rationale": "Paiement mobile"},
    ],
}


def _round(decision: str, program: str | None = None, phase: str | None = None) -> dict[str, Any]:
    return {
        "name": "Levée phase 1",
        "decision_id": decision,
        "program_id": program,
        "phase_id": phase,
        "reference_price": "10000",
        "founder_price": "5000",
        "opened_on": "2026-11-02",
        "rationale": "Financer la phase 1",
    }


def test_programs_need_a_session(client: TestClient) -> None:
    assert client.get("/api/capital/programs").status_code == 401
    assert client.post("/api/capital/rounds", json={}).status_code in (401, 403)


def test_a_round_needs_an_effective_decision(team: Team) -> None:
    created = _post(team, team.finance, "/api/capital/programs", PROGRAM)
    assert created.status_code == 201, created.text
    program = created.json()["programs"][0]
    assert [p["position"] for p in program["phases"]] == [1, 2]
    # Inscrite par la finance, la décision attend la confirmation du Président.
    pending = _decision(team, team.finance)
    refused = _post(team, team.finance, "/api/capital/rounds", _round(pending, program["id"]))
    assert refused.status_code == 422 and _code(refused) == "decision_not_effective"
    effective = _decision(team, team.president)
    other_phase = _post(team, team.finance, "/api/capital/programs", {**PROGRAM, "name": "Autre"})
    foreign = other_phase.json()["programs"][1]["phases"][0]["id"]
    mismatch = _post(
        team, team.finance, "/api/capital/rounds", _round(effective, program["id"], foreign)
    )
    assert _code(mismatch) == "phase_not_found"
    phase = program["phases"][0]["id"]
    ok = _post(team, team.finance, "/api/capital/rounds", _round(effective, program["id"], phase))
    assert ok.status_code == 201, ok.text
    assert ok.json()["rounds"][0]["decision_title"] == "Prix de la phase 1"


def test_only_finance_and_president_create(team: Team, app_engine: Engine) -> None:
    for sub in (team.founder, team.employee):
        assert _post(team, sub, "/api/capital/programs", PROGRAM).status_code == 403
    assert _post(team, team.president, "/api/capital/programs", PROGRAM).status_code == 201
    client, _ = team.as_(team.founder)
    assert client.get("/api/capital/programs").json()["can_manage"] is False
    client, _ = team.as_(team.employee)
    assert client.get("/api/capital/programs").status_code == 403


def test_subscriptions_carry_the_round_price_and_fund_the_program(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    program = _post(team, team.finance, "/api/capital/programs", PROGRAM).json()["programs"][0]
    decision = _decision(team, team.president)
    funding = _post(
        team, team.finance, "/api/capital/rounds", _round(decision, program["id"])
    ).json()["rounds"][0]["id"]
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    # RG-08 : l'associé extérieur paie le prix « tous », pas le prix fondateur.
    wrong = _propose(
        team,
        {
            **_subscription(associate, 10, "50000"),
            "unit_price": "5000",
            "funding_round_id": funding,
        },
    )
    assert wrong.status_code == 422 and _code(wrong) == "funding_round_price"
    good = _propose(
        team,
        {
            **_subscription(associate, 10, "100000"),
            "unit_price": "10000",
            "funding_round_id": funding,
        },
    )
    assert good.status_code == 201, good.text
    # RG-47 : le prix copié de la levée (RG-07) fixe aussi le montant, en XAF comme lui.
    linked = {**_subscription(associate, 10, "5"), "funding_round_id": funding}
    del linked["unit_price"]
    assert _code(_propose(team, linked)) == "movement_amount_mismatch"
    euros = {**linked, "currency": "EUR", "amount_original": "100000"}
    assert _code(_propose(team, euros)) == "movement_round_currency"
    subscription = good.json()["id"]
    payment = _propose(
        team,
        {
            "type": "capital_payment",
            "shareholder_id": associate,
            "subscription_id": subscription,
            "shares": 0,
            "currency": "XAF",
            "amount_original": "40000",
            "occurred_on": "2026-11-03",
            "rationale": "Libération partielle",
        },
    ).json()["id"]
    for movement in (subscription, payment):
        _act(team, team.president, movement, "validate")
    client, _ = team.as_(team.finance)
    assert client.get("/api/capital/programs").json()["programs"][0]["raised_xaf"] == "0"
    period = objection_period(settings.capital_objection_days)
    make_effective(app_engine, team.clock.now + period.initial, period)
    # L'argent levé par le programme : les libérations effectives seulement.
    assert client.get("/api/capital/programs").json()["programs"][0]["raised_xaf"] == "40000"


def test_programs_are_append_only(team: Team, app_engine: Engine) -> None:
    _post(team, team.finance, "/api/capital/programs", PROGRAM)
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.investment_programs SET name = 'x'",
            "DELETE FROM jini.program_phases",
            "DELETE FROM jini.funding_rounds",
        ):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(statement))
            c.rollback()
