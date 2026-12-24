"""Fiche par actionnaire (SPEC §6.B, D41) : chiffres d'après les mouvements effectifs, fiche
d'autrui réservée à qui voit tout le capital, programmes financés et prêts."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine

from jini.capital.service import make_effective, objection_period
from jini.identity.roles import Capacity

from .capital_support import Team, _act, _propose, _register, _subscription


def _sheet(team: Team, sub: str, shareholder: str | None = None) -> Any:
    client, _ = team.as_(sub)
    query = f"?shareholder_id={shareholder}" if shareholder else ""
    return client.get(f"/api/capital/sheet{query}")


def test_sheet_needs_a_session(client: TestClient) -> None:
    assert client.get("/api/capital/sheet").status_code == 401


def test_sheet_counts_effective_movements_and_scopes(
    team: Team, app_engine: Engine, settings: Any, create_user: Any, assign: Any
) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    other_sub = create_user()
    assign(other_sub, capacity=Capacity.EXTERNAL_SHAREHOLDER)
    other = _register(team, app_engine, other_sub, "external_shareholder")
    period = objection_period(settings.capital_objection_days)
    # Associé : 300 actions souscrites pour 3 000 000, 1 000 000 libérés ; l'autre : 100 actions.
    mine = _propose(
        team, {**_subscription(associate, 300, "3000000"), "due_date": "2027-06-30"}
    ).json()["id"]
    theirs = _propose(team, _subscription(other, 100, "1000000")).json()["id"]
    payment = _propose(
        team,
        {
            "type": "capital_payment",
            "shareholder_id": associate,
            "subscription_id": mine,
            "shares": 0,
            "currency": "XAF",
            "amount_original": "1000000",
            "occurred_on": "2026-11-03",
            "rationale": "Libération partielle",
        },
    ).json()["id"]
    for movement in (mine, theirs, payment):
        _act(team, team.president, movement, "validate")
    pending = _propose(team, _subscription(associate, 50, "500000")).json()["id"]
    make_effective(app_engine, team.clock.now + period.initial, period)

    own = _sheet(team, team.associate)
    assert own.status_code == 200, own.text
    body = own.json()
    assert body["mine"] is True and body["shares"] == 300 and body["total_shares"] == 400
    assert body["percent"] == "75.00"
    assert (body["subscribed_xaf"], body["paid_xaf"], body["remaining_xaf"]) == (
        "3000000",
        "1000000",
        "2000000",
    )
    assert body["next_due"] == "2027-06-30"
    statuses = {line["id"]: line["status"] for line in body["subscriptions"]}
    assert statuses[mine] == "effective" and statuses[pending] != "effective"
    # La fiche d'un autre associé : introuvable pour l'associé, visible pour un fondateur.
    assert _sheet(team, team.associate, other).status_code == 404
    founder_view = _sheet(team, team.founder, other)
    assert founder_view.status_code == 200 and founder_view.json()["mine"] is False
    assert _sheet(team, team.employee).status_code == 403


def test_a_person_without_shareholder_record_has_no_sheet(team: Team) -> None:
    # Le Président voit le capital, mais n'est pas actionnaire dans ce décor.
    assert _sheet(team, team.president).status_code == 404
