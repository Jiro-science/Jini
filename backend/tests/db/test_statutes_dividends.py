"""Paramètres statutaires (§7.1, circuit 5.5), dividendes (§6.B, RG-09) et export chiffré.

- Une valeur statutaire exige une décision effective, suit le circuit (finance propose, Président
  valide, opposition des fondateurs) et n'est en vigueur qu'une fois effective.
- Sans réserve légale ni règle de répartition en vigueur, aucune distribution n'est possible.
- La répartition suit la règle saisie, d'après la situation à la date de la décision.
- L'export du registre : fondateurs seulement, vrai chiffrement Excel, audité et ancré.
"""

import io
import zipfile
from typing import Any

import msoffcrypto
import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.capital.circuit import make_effective as circuit_effective
from jini.capital.service import make_effective, objection_period
from jini.dates import local_day
from jini.dividends.service import CIRCUIT as DIVIDENDS
from jini.statutes.service import CIRCUIT as STATUTES

from .capital_support import Team, _act, _code, _propose, _register, _subscription, together


def _post(team: Team, sub: str, path: str, body: Any = None) -> Any:
    client, csrf = team.as_(sub)
    return client.post(path, json=body, headers=csrf)


def _get(team: Team, sub: str, path: str) -> Any:
    client, _ = team.as_(sub)
    return client.get(path)


def _decision(team: Team, sub: str, day: str = "2026-11-10") -> str:
    body = {"decided_on": day, "title": "Assemblée annuelle", "summary": "Statuts et dividendes"}
    response = _post(team, sub, "/api/decisions", body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _set(team: Team, decision: str, key: str, value: str) -> str:
    body = {"key": key, "value": value, "decision_id": decision, "rationale": "Nouveaux statuts"}
    response = _post(team, team.finance, "/api/statutes/changes", body)
    assert response.status_code == 201, response.text
    change = str(response.json()["id"])
    validated = _post(team, team.president, f"/api/statutes/changes/{change}/validate")
    assert validated.status_code == 200, validated.text
    return change


def _later(team: Team, app_engine: Engine, settings: Any) -> None:
    period = objection_period(settings.capital_objection_days)
    at = team.clock.now + period.initial
    make_effective(app_engine, at, period)
    circuit_effective(app_engine, STATUTES, at, period)
    circuit_effective(app_engine, DIVIDENDS, at, period)


def _values(team: Team, sub: str) -> dict[str, str | None]:
    body = _get(team, sub, "/api/statutes").json()
    return {p["key"]: p["value"] for p in body["parameters"]}


def test_routes_need_a_session(client: TestClient) -> None:
    assert client.get("/api/statutes").status_code == 401
    assert client.get("/api/dividends").status_code == 401
    assert client.post("/api/capital/export", json={}).status_code in (401, 403)


def test_a_statutory_value_follows_the_circuit(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    decision = _decision(team, team.president)
    body = {"key": "legal_reserve_rate", "value": "10", "decision_id": decision}
    # Valeur non valable, paramètre inconnu, sans pourquoi : refusés.
    bad = _post(
        team,
        team.finance,
        "/api/statutes/changes",
        {**body, "value": "200", "rationale": "Statuts"},
    )
    assert _code(bad) == "statutory_value_invalid"
    unknown = {**body, "key": "nope", "rationale": "Statuts"}
    assert _code(_post(team, team.finance, "/api/statutes/changes", unknown)) == (
        "statutory_value_invalid"
    )
    # Ni l'associé, ni l'employé, ni le fondateur ne proposent.
    for sub in (team.associate, team.employee):
        assert (
            _post(team, sub, "/api/statutes/changes", {**body, "rationale": "x" * 5}).status_code
            == 403
        )
    founder = _post(team, team.founder, "/api/statutes/changes", {**body, "rationale": "Statuts"})
    assert founder.status_code == 403

    created = _post(team, team.finance, "/api/statutes/changes", {**body, "rationale": "Statuts"})
    assert created.status_code == 201, created.text
    change = created.json()["id"]
    # Personne ne valide sa propre proposition ; le fondateur s'oppose seulement après validation.
    assert _post(team, team.finance, f"/api/statutes/changes/{change}/validate").status_code == 403
    assert _values(team, team.founder)["legal_reserve_rate"] is None
    assert (
        _post(team, team.president, f"/api/statutes/changes/{change}/validate").json()["status"]
        == "validated"
    )
    # Pendant le délai, la valeur n'est pas encore en vigueur.
    assert _values(team, team.founder)["legal_reserve_rate"] is None
    _later(team, app_engine, settings)
    assert _values(team, team.founder)["legal_reserve_rate"] == "10"
    assert _get(team, team.associate, "/api/statutes").status_code == 403


def test_a_founder_opposes_a_statutory_value(team: Team, app_engine: Engine, settings: Any) -> None:
    decision = _decision(team, team.president)
    change = _set(team, decision, "legal_reserve_cap", "20")
    opposed = _post(
        team, team.founder, f"/api/statutes/changes/{change}/oppose", {"reason": "Pas voté"}
    )
    assert opposed.json()["status"] == "suspended"
    _later(team, app_engine, settings)
    assert _values(team, team.founder)["legal_reserve_cap"] is None


def test_a_statutory_value_needs_an_effective_decision(team: Team) -> None:
    pending = _decision(team, team.finance)  # inscrite par la finance : attend le Président
    body = {"key": "preemption_days", "value": "30", "decision_id": pending, "rationale": "Pacte"}
    assert _code(_post(team, team.finance, "/api/statutes/changes", body)) == (
        "decision_not_effective"
    )


def _capital(team: Team, app_engine: Engine, settings: Any) -> tuple[str, str]:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    founder = _register(team, app_engine, team.founder, "founder")
    ids = [
        _propose(team, _subscription(associate, 300, "3000000")).json()["id"],
        _propose(team, _subscription(founder, 700, "7000000")).json()["id"],
    ]
    for movement in ids:
        assert _act(team, team.president, movement, "validate").status_code == 200
    return associate, founder


PROPOSAL = {
    "fiscal_year": 2026,
    "profit_xaf": "10000000",
    "reserve_allocation_xaf": "1000000",
    "amount_xaf": "5000000",
}


def test_no_distribution_without_legal_reserve(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    _capital(team, app_engine, settings)
    decision = _decision(team, team.president)
    _later(team, app_engine, settings)
    body = {**PROPOSAL, "decision_id": decision}
    preview = _post(team, team.finance, "/api/dividends/preview", body)
    assert preview.status_code == 200, preview.text
    assert preview.json()["allowed"] is False
    assert set(preview.json()["missing"]) == {
        "legal_reserve_rate",
        "legal_reserve_cap",
        "dividend_rule",
    }
    assert _code(_post(team, team.finance, "/api/dividends", body)) == "dividend_blocked"
    view = _get(team, team.founder, "/api/dividends").json()
    assert len(view["statutes"]["missing"]) == 3


def test_dividends_follow_the_statutory_rule(team: Team, app_engine: Engine, settings: Any) -> None:
    associate, founder = _capital(team, app_engine, settings)
    statutes = _decision(team, team.president)
    for key, value in (
        ("legal_reserve_rate", "10"),
        ("legal_reserve_cap", "20"),
        ("dividend_rule", "pro_rata_shares"),
    ):
        _set(team, statutes, key, value)
    _later(team, app_engine, settings)
    decision = _decision(team, team.president, local_day(team.clock.now).isoformat())
    body = {**PROPOSAL, "decision_id": decision}

    low = _post(
        team, team.finance, "/api/dividends/preview", {**body, "reserve_allocation_xaf": "10"}
    ).json()
    assert low["allowed"] is False and low["minimum_reserve_xaf"] == "1000000"
    inexact = _post(
        team, team.finance, "/api/dividends/preview", {**body, "amount_xaf": "5000001"}
    ).json()
    assert inexact["allowed"] is False and inexact["nearest_exact_xaf"] == "5000000"

    preview = _post(team, team.finance, "/api/dividends/preview", body).json()
    assert preview["allowed"] is True, preview
    parts = {line["shareholder_id"]: line["amount_xaf"] for line in preview["lines"]}
    assert parts == {associate: "1500000", founder: "3500000"}
    assert _post(team, team.employee, "/api/dividends", body).status_code == 403
    created = _post(team, team.finance, "/api/dividends", body)
    assert created.status_code == 201, created.text
    distribution = created.json()["id"]
    assert _post(team, team.finance, f"/api/dividends/{distribution}/validate").status_code == 403
    assert _post(team, team.president, f"/api/dividends/{distribution}/validate").status_code == 200

    # L'associé ne voit rien avant l'effet, puis sa seule part.
    assert _get(team, team.associate, "/api/dividends").json()["distributions"] == []
    _later(team, app_engine, settings)
    seen = _get(team, team.associate, "/api/dividends").json()
    assert seen["detail"] is False and seen["statutes"] is None
    assert [line["amount_xaf"] for line in seen["distributions"][0]["lines"]] == ["1500000"]
    full = _get(team, team.founder, "/api/dividends").json()
    assert len(full["distributions"][0]["lines"]) == 2
    assert full["distributions"][0]["status"] == "effective"
    assert _get(team, team.employee, "/api/dividends").status_code == 403


def test_dividend_tables_are_append_only(app_engine: Engine, migrated_db: None) -> None:
    for statement in (
        "DELETE FROM jini.dividend_lines",
        "UPDATE jini.dividend_distributions SET amount_xaf = 1",
        "DELETE FROM jini.statutory_changes",
        "UPDATE jini.statutory_change_events SET kind = 'effective'",
    ):
        with pytest.raises(Exception, match="permission denied"), app_engine.begin() as c:
            c.execute(text(statement))


def test_export_is_encrypted_founders_only_and_anchored(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    _capital(team, app_engine, settings)
    password = {"password": "une phrase de passe solide"}
    for sub in (team.president, team.finance, team.associate):
        assert _post(team, sub, "/api/capital/export", password).status_code == 403
    assert (
        _post(team, team.founder, "/api/capital/export", {"password": "court"}).status_code == 422
    )
    response = _post(team, team.founder, "/api/capital/export", password)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.content[:4] == bytes.fromhex("d0cf11e0")  # conteneur chiffré, pas un zip
    with pytest.raises(zipfile.BadZipFile):
        openpyxl.load_workbook(io.BytesIO(response.content))
    office = msoffcrypto.OfficeFile(io.BytesIO(response.content))
    office.load_key(password=password["password"])
    plain = io.BytesIO()
    office.decrypt(plain)
    book = openpyxl.load_workbook(plain)
    assert book.sheetnames == ["Export", "Répartition", "Mouvements"]
    assert book["Mouvements"].max_row == 3
    with app_engine.connect() as c:
        audited = c.execute(
            text("SELECT count(*) FROM jini.audit_events WHERE action = 'capital.exported'")
        ).scalar_one()
        anchored = c.execute(
            text("SELECT count(*) FROM jini.anchor_requests WHERE reason = 'capital.exported'")
        ).scalar_one()
    assert audited >= 1 and anchored >= 1
    # Le mot de passe n'apparaît nulle part dans le journal.
    with app_engine.connect() as c:
        leaked = c.execute(
            text("SELECT count(*) FROM jini.audit_events WHERE CAST(after AS text) LIKE '%phrase%'")
        ).scalar_one()
    assert leaked == 0


def _ready(team: Team, app_engine: Engine, settings: Any) -> dict[str, Any]:
    _capital(team, app_engine, settings)
    statutes = _decision(team, team.president)
    for key, value in (
        ("legal_reserve_rate", "10"),
        ("legal_reserve_cap", "20"),
        ("dividend_rule", "pro_rata_shares"),
    ):
        _set(team, statutes, key, value)
    _later(team, app_engine, settings)
    return {**PROPOSAL, "decision_id": _decision(team, team.president, "2026-11-10")}


def test_a_decision_gives_one_distribution_per_year(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    body = _ready(team, app_engine, settings)
    # Quatre propositions au même instant : une seule passe.
    sent = together(lambda: _post(team, team.finance, "/api/dividends", body))
    assert sorted(r.status_code for r in sent) == [201, 409, 409, 409]
    first = next(r for r in sent if r.status_code == 201).json()["id"]
    for path in ("/api/dividends", "/api/dividends/preview"):
        assert _code(_post(team, team.finance, path, body)) == "dividend_already_recorded"
    assert (
        _post(team, team.finance, "/api/dividends", {**body, "fiscal_year": 2025}).status_code
        == 201
    )
    # Refusée, elle laisse la place à une autre.
    _post(team, team.president, f"/api/dividends/{first}/reject", {"reason": "Montant faux"})
    assert _post(team, team.finance, "/api/dividends", body).status_code == 201


def test_a_wrong_distribution_is_replaced_by_its_correction(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    body = _ready(team, app_engine, settings)
    wrong = _post(team, team.finance, "/api/dividends", body).json()["id"]
    fixed = {
        **body,
        "amount_xaf": "4000000",
        "reserve_allocation_xaf": "1000000",
        "reserve_before_xaf": "0",
        "corrects_id": wrong,
        "correction_reason": "Montant mal recopié",
    }
    # Pas encore effective : rien à corriger. Et jamais sans pourquoi.
    assert _code(_post(team, team.finance, "/api/dividends", fixed)) == "dividend_already_recorded"
    _post(team, team.president, f"/api/dividends/{wrong}/validate")
    _later(team, app_engine, settings)
    for reason in (None, "  "):
        silent = {**fixed, "correction_reason": reason}
        assert _post(team, team.finance, "/api/dividends", silent).status_code == 422
    assert _post(team, team.president, "/api/dividends", fixed).status_code == 403

    created = _post(team, team.finance, "/api/dividends", fixed)
    assert created.status_code == 201, created.text
    correction = created.json()["id"]
    # Tant qu'elle suit son circuit, la première compte, et une seconde correction attend.
    assert _code(_post(team, team.finance, "/api/dividends", fixed)) == "dividend_already_recorded"
    seen = _get(team, team.associate, "/api/dividends").json()["distributions"]
    assert [(d["id"], d["status"]) for d in seen] == [(wrong, "effective")]
    _post(team, team.president, f"/api/dividends/{correction}/validate")
    _later(team, app_engine, settings)

    view = _get(team, team.finance, "/api/dividends").json()
    found = {d["id"]: d for d in view["distributions"]}
    assert found[wrong]["status"] == "corrected" and found[wrong]["can_correct"] is False
    assert found[correction]["status"] == "effective" and found[correction]["can_correct"] is True
    assert found[correction]["correction_reason"] == "Montant mal recopié"
    # La réserve ne compte qu'une fois ; l'associé voit les deux, sans le pourquoi interne.
    assert view["reserve_before_xaf"] == "1000000"
    mine = _get(team, team.associate, "/api/dividends").json()["distributions"]
    assert {d["status"] for d in mine} == {"effective", "corrected"}
    assert all(d["correction_reason"] is None and d["proposal"] is None for d in mine)
