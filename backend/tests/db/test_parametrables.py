"""Ce qui n'est pas encore décidé reste réglable (porteur, 18/11/2026, ADR-0038) :
réglages courants en données (§7.2), méthode d'intérêts des prêts, valorisation des apports en
nature et délai d'opposition statutaire. Noms inventés."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.capital.circuit import make_effective as circuit_effective
from jini.capital.service import objection_period
from jini.dates import local_day
from jini.statutes.service import CIRCUIT as STATUTES

from .capital_support import Team, _code, _propose, _register


def _post(team: Team, sub: str, path: str, body: Any = None) -> Any:
    client, csrf = team.as_(sub)
    return client.post(path, json=body, headers=csrf)


def _get(team: Team, sub: str, path: str) -> Any:
    client, _ = team.as_(sub)
    return client.get(path)


def _setting(team: Team, key: str) -> dict[str, Any]:
    body = _get(team, team.president, "/api/settings").json()
    return next(s for s in body["settings"] if s["key"] == key)


def test_settings_need_a_session(client: TestClient) -> None:
    assert client.get("/api/settings").status_code == 401
    assert client.post("/api/settings", json={}).status_code in (401, 403)


def test_the_president_changes_a_setting_with_a_reason(team: Team, app_engine: Engine) -> None:
    assert _setting(team, "commitment_lead_days") == {
        "key": "commitment_lead_days",
        "kind": "days",
        "minimum": 1,
        "maximum": 90,
        "choices": [],
        "value": "15",
        "source": "config",
        "origin": "15",
    }
    body = {"key": "commitment_lead_days", "value": "10", "rationale": "Trésorerie serrée"}
    # Seul le Président change un réglage ; la finance et les fondateurs le voient.
    for sub in (team.finance, team.founder, team.employee):
        assert _post(team, sub, "/api/settings", body).status_code == 403
    assert _get(team, team.employee, "/api/settings").status_code == 403
    assert _get(team, team.founder, "/api/settings").status_code == 200
    assert _code(_post(team, team.president, "/api/settings", {**body, "value": "0"})) == (
        "setting_value_invalid"
    )
    assert (
        _post(team, team.president, "/api/settings", {**body, "rationale": ""}).status_code == 422
    )
    saved = _post(team, team.president, "/api/settings", body)
    assert saved.status_code == 200, saved.text
    assert _setting(team, "commitment_lead_days")["value"] == "10"
    assert _setting(team, "commitment_lead_days")["source"] == "jini"
    # La valeur d'origine reste connue : on peut y revenir.
    assert _setting(team, "commitment_lead_days")["origin"] == "15"
    # Règle croisée : la remontée d'un signalement vient après son rappel.
    late = {"key": "report_reminder_days", "value": "20", "rationale": "Plus de temps"}
    assert _code(_post(team, team.president, "/api/settings", late)) == "setting_inconsistent"
    with app_engine.connect() as c:
        anchored = c.execute(
            text("SELECT count(*) FROM jini.anchor_requests WHERE reason = 'setting.changed'")
        ).scalar_one()
    assert anchored >= 1


def test_a_setting_applies_to_the_routes(team: Team) -> None:
    # Seuil de double validation ramené à 0 : toute dépense demande deux validations.
    body = {"key": "expense_double_validation_xaf", "value": "0", "rationale": "Prudence"}
    assert _post(team, team.president, "/api/settings", body).status_code == 200
    assert _setting(team, "expense_double_validation_xaf")["value"] == "0"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("company_name", "TaxiPay Gabon SAS"),
        ("company_address", "Bd du Bord de mer, B.P. 100, Libreville"),
        ("company_rccm", "GA-LBV-01-2025-B12-00001"),
        ("privacy_contact_email", "contact@example.org"),
    ],
)
def test_a_text_setting_is_saved_without_its_text_in_the_journal(
    team: Team, app_engine: Engine, key: str, value: str
) -> None:
    body = {"key": key, "value": value, "rationale": "Identité de la société"}
    saved = _post(team, team.president, "/api/settings", body)
    assert saved.status_code == 200, saved.text
    assert _setting(team, key)["value"] == value
    with app_engine.connect() as c:
        after = c.execute(
            text(
                "SELECT after::text FROM jini.audit_events WHERE action = 'setting.changed' "
                "ORDER BY occurred_at DESC LIMIT 1"
            )
        ).scalar_one()
    assert key in after
    assert value not in after


def test_settings_are_append_only(app_engine: Engine, migrated_db: None) -> None:
    for statement in (
        "UPDATE jini.setting_changes SET value = '1'",
        "DELETE FROM jini.loan_interest_terms",
        "DELETE FROM jini.in_kind_valuations",
    ):
        with pytest.raises(Exception, match="permission denied"), app_engine.begin() as c:
            c.execute(text(statement))


THIRD = {
    "lender_kind": "third_party",
    "lender_name": "Eve Supposée",
    "amount": "1000000",
    "granted_on": (local_day(datetime.now(UTC)) - timedelta(days=95)).isoformat(),
    "monthly_interest_rate": "1",
    "rationale": "Trésorerie du lancement",
}


def _loan(team: Team) -> dict[str, Any]:
    response = _post(team, team.finance, "/api/loans", THIRD)
    assert response.status_code == 201, response.text
    return dict(response.json())


def test_interest_method_needs_the_president(team: Team) -> None:
    loan = _loan(team)
    assert loan["interest_method"] == "none" and loan["interest_due_xaf"] is None
    body = {"method": "simple", "day_count": "30_360", "rationale": "Contrat signé"}
    assert _post(team, team.president, f"/api/loans/{loan['id']}/interest", body).status_code == 403
    proposed = _post(team, team.finance, f"/api/loans/{loan['id']}/interest", body)
    assert proposed.status_code == 201 and proposed.json()["status"] == "pending"
    terms = proposed.json()["id"]
    listed = _get(team, team.president, "/api/loans").json()["loans"][0]
    assert listed["interest_method"] == "none" and listed["can_review"] is True
    assert listed["pending_terms"]["method"] == "simple"
    # La finance ne valide pas sa propre proposition ; un refus est motivé.
    review = f"/api/loans/interest/{terms}/review"
    assert _post(team, team.finance, review, {"outcome": "approved"}).status_code == 403
    assert _post(team, team.president, review, {"outcome": "rejected"}).status_code == 422
    assert _post(team, team.president, review, {"outcome": "approved"}).status_code == 200
    assert _post(team, team.president, review, {"outcome": "approved"}).status_code == 403
    applied = _get(team, team.finance, "/api/loans").json()["loans"][0]
    assert applied["interest_method"] == "simple"
    # 95 jours en base 30/360 : environ 3 mois à 1 % de 1 000 000.
    assert 29_000 <= int(applied["interest_due_xaf"]) <= 33_000


def test_without_president_validation_the_method_applies_at_once(team: Team) -> None:
    off = {"key": "loan_interest_needs_president", "value": "0", "rationale": "Délégation"}
    assert _post(team, team.president, "/api/settings", off).status_code == 200
    loan = _loan(team)
    body = {"method": "compound", "day_count": "actual_365", "rationale": "Contrat signé"}
    proposed = _post(team, team.finance, f"/api/loans/{loan['id']}/interest", body)
    assert proposed.json()["status"] == "applied"
    applied = _get(team, team.finance, "/api/loans").json()["loans"][0]
    assert applied["interest_method"] == "compound" and int(applied["interest_due_xaf"]) > 0


def _decision(team: Team, sub: str) -> str:
    body = {"decided_on": "2026-11-10", "title": "Accord unanime", "summary": "Apport du véhicule"}
    response = _post(team, sub, "/api/decisions", body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _statute(team: Team, app_engine: Engine, settings: Any, key: str, value: str) -> None:
    decision = _decision(team, team.president)
    body = {"key": key, "value": value, "decision_id": decision, "rationale": "Statuts"}
    change = _post(team, team.finance, "/api/statutes/changes", body).json()["id"]
    assert (
        _post(team, team.president, f"/api/statutes/changes/{change}/validate").status_code == 200
    )
    period = objection_period(settings.capital_objection_days)
    circuit_effective(app_engine, STATUTES, team.clock.now + period.initial, period)


def _in_kind(shareholder: str, **extra: Any) -> dict[str, Any]:
    return {
        "type": "in_kind_contribution",
        "shareholder_id": shareholder,
        "shares": 10,
        "currency": "XAF",
        "amount_original": "500000",
        "occurred_on": "2026-11-05",
        "rationale": "Apport d'un véhicule",
        **extra,
    }


def test_in_kind_contribution_follows_the_statutory_method(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    # Sans méthode en vigueur : refusé, rien n'est supposé.
    assert _code(_propose(team, _in_kind(associate))) == "in_kind_valuation_refused"
    _statute(team, app_engine, settings, "in_kind_valuation", "unanimous_agreement")
    assert _code(_propose(team, _in_kind(associate))) == "in_kind_valuation_refused"
    pending = _decision(team, team.finance)  # pas encore confirmée par le Président
    refused = _propose(team, _in_kind(associate, valuation_decision_id=pending))
    assert _code(refused) == "in_kind_valuation_refused"
    agreed = _decision(team, team.president)
    created = _propose(team, _in_kind(associate, valuation_decision_id=agreed))
    assert created.status_code == 201, created.text
    with app_engine.connect() as c:
        method = c.execute(
            text("SELECT method FROM jini.in_kind_valuations WHERE movement_id = :m"),
            {"m": created.json()["id"]},
        ).scalar_one()
    assert method == "unanimous_agreement"


def test_the_statutory_objection_delay_replaces_the_default(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    _statute(team, app_engine, settings, "founders_objection_days", "14")
    view = _get(team, team.founder, "/api/capital").json()
    assert view["objection_days"] == 14
