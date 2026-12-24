"""Transparence des apports (SPEC §6.B, §3.2) : phase par phase, avec justificatifs ; un associé
extérieur ne voit que les siens, justificatifs compris. Noms inventés."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from jini.capital.service import make_effective, objection_period
from jini.files.storage import MemoryFileStore
from jini.signatures import certificate

from .capital_support import Team, _act, _propose, _register, _subscription
from .test_files import _upload
from .test_files import store as store
from .test_programs import PROGRAM, _decision, _post, _round

NOBODY = "00000000-0000-0000-0000-000000000000"
PROOF = certificate.render(["Avis de virement fictif"])


def _get(team: Team, sub: str, path: str) -> Any:
    client, _ = team.as_(sub)
    return client.get(path)


def _settle(team: Team, engine: Engine, settings: Any, movements: list[str]) -> None:
    for movement in movements:
        assert _act(team, team.president, movement, "validate").status_code == 200
    period = objection_period(settings.capital_objection_days)
    team.clock.now += period.initial
    make_effective(engine, team.clock.now, period)
    team.clients.clear()  # une semaine plus tard, les sessions sont fermées


@pytest.fixture
def paid(
    team: Team, app_engine: Engine, settings: Any, store: MemoryFileStore
) -> dict[str, dict[str, str]]:
    """Un fondateur et un associé, chacun un versement justifié dans la phase 1."""
    created = _post(team, team.finance, "/api/capital/programs", PROGRAM).json()["programs"][0]
    phase = created["phases"][0]["id"]
    terms = {**_round(_decision(team, team.president), created["id"], phase)}
    terms["founder_price"] = None
    funding = _post(team, team.finance, "/api/capital/rounds", terms).json()["rounds"][0]["id"]
    people = {team.founder: "founder", team.associate: "external_shareholder"}
    result = {}
    for sub, kind in people.items():
        holder = _register(team, app_engine, sub, kind)
        body = {**_subscription(holder), "funding_round_id": funding}
        result[sub] = {"holder": holder, "subscription": _propose(team, body).json()["id"]}
    _settle(team, app_engine, settings, [r["subscription"] for r in result.values()])
    for record, amount in zip(result.values(), ("1000000", "250000"), strict=True):
        client, csrf = team.as_(team.finance)
        sent = _upload(client, csrf["X-CSRF-Token"], "avis.pdf", PROOF)
        assert sent.status_code == 201, sent.text
        record["file"] = sent.json()["id"]
        payment = _propose(
            team,
            {
                "type": "capital_payment",
                "shareholder_id": record["holder"],
                "subscription_id": record["subscription"],
                "shares": 0,
                "currency": "XAF",
                "amount_original": amount,
                "occurred_on": "2026-11-05",
                "rationale": "Virement reçu",
                "file_ids": [record["file"]],
            },
        )
        assert payment.status_code == 201, payment.text
        record["payment"] = payment.json()["id"]
    _settle(team, app_engine, settings, [r["payment"] for r in result.values()])
    return result


def test_contributions_need_a_session(client: TestClient) -> None:
    assert client.get("/api/capital/contributions").status_code == 401
    assert client.get(f"/api/capital/movements/{NOBODY}/files").status_code == 401
    assert client.get("/api/capital/movements/files/download/x").status_code == 401
    link = client.post(f"/api/capital/movements/{NOBODY}/files/{NOBODY}/link")
    assert link.status_code in (401, 403)


def test_who_contributed_what_in_each_phase(team: Team, paid: dict[str, dict[str, str]]) -> None:
    for sub in (team.founder, team.president, team.finance):
        view = _get(team, sub, "/api/capital/contributions").json()
        [stage] = view["stages"]
        assert view["everyone"] and stage["title"] == "Phase 1"
        assert stage["program"] == PROGRAM["name"] and float(stage["paid_xaf"]) == 1_250_000
        founder, associate = stage["contributions"]
        assert [c["percent"] for c in (founder, associate)] == ["80.0", "20.0"]
        assert float(associate["remaining_xaf"]) == 750_000
        assert [p["files"] for p in associate["payments"]] == [1]
        assert founder["rank"] != associate["rank"]


def test_an_outside_shareholder_sees_only_his_own(
    team: Team, paid: dict[str, dict[str, str]]
) -> None:
    view = _get(team, team.associate, "/api/capital/contributions").json()
    [stage] = view["stages"]
    assert view["everyone"] is False
    assert [c["shareholder_id"] for c in stage["contributions"]] == [paid[team.associate]["holder"]]
    # Ni total de la phase ni pourcentage : ils révéleraient l'apport des autres.
    assert stage["paid_xaf"] is None and stage["contributions"][0]["percent"] is None
    assert _get(team, team.employee, "/api/capital/contributions").status_code == 403


def test_a_proof_opens_once_and_only_for_whoever_sees_the_movement(
    team: Team, paid: dict[str, dict[str, str]]
) -> None:
    own, other = paid[team.associate], paid[team.founder]

    def link(sub: str, record: dict[str, str]) -> Any:
        path = f"/api/capital/movements/{record['payment']}/files/{record['file']}/link"
        return _post(team, sub, path, {})

    assert (
        _get(team, team.associate, f"/api/capital/movements/{other['payment']}/files").status_code
        == 404
    )
    assert link(team.associate, other).status_code == 404
    assert link(team.employee, own).status_code == 403
    for sub, record in ((team.associate, own), (team.founder, own), (team.founder, other)):
        url = link(sub, record).json()["url"]
        assert _get(team, team.finance, url).status_code == 404  # lien d'une autre personne
        served = _get(team, sub, url)
        assert served.status_code == 200 and served.content.startswith(b"%PDF")
        assert _get(team, sub, url).status_code == 404


def test_only_an_employee_is_offered_payslips(team: Team, paid: dict[str, dict[str, str]]) -> None:
    for sub, expected in ((team.associate, False), (team.employee, True)):
        assert _get(team, sub, "/api/me").json()["employed"] is expected
        sections = {s["id"] for s in _get(team, sub, "/api/guide").json()["sections"]}
        assert ("fiches-de-paie" in sections) is expected
