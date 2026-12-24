"""Patrimoine (§6.E, RG-14) : qui gère selon le réglage du Président, achat confirmé avec sa
dépense, don déclaré puis confirmé, états, attributaire, périmètre, ajout seul. Noms inventés."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.dates import local_day

from .capital_support import _code
from .test_expenses import Office
from .test_expenses import office as office


def _post(place: Office, sub: str, path: str, body: Any = None) -> Any:
    client, csrf = place.team.as_(sub)
    return client.post(path, json=body, headers=csrf)


def _get(place: Office, sub: str) -> Any:
    client, _ = place.team.as_(sub)
    return client.get("/api/assets")


def _laptop(place: Office, **extra: Any) -> dict[str, Any]:
    return {
        "name": "Ordinateur portable",
        "category": "Informatique",
        "department_id": place.ops,
        "origin": "purchase",
        "acquired_on": "2026-11-10",
        "rationale": "Poste de travail du support",
        "expense_category_id": place.category,
        "amount": "450000",
        **extra,
    }


def test_an_asset_dates_from_the_company_to_today(office: Office) -> None:
    team = office.team
    early = _post(office, team.finance, "/api/assets", _laptop(office, acquired_on="2024-12-31"))
    assert early.status_code == 422
    tomorrow = (local_day(team.clock.now) + timedelta(days=1)).isoformat()
    late = _post(office, team.finance, "/api/assets", _laptop(office, acquired_on=tomorrow))
    assert late.status_code == 422 and _code(late) == "asset_in_future"
    first = _post(office, team.finance, "/api/assets", _laptop(office, acquired_on="2025-01-01"))
    assert first.status_code == 201, first.text


def _set_mode(place: Office, mode: str) -> None:
    body = {"key": "asset_managers", "value": mode, "rationale": "Organisation du patrimoine"}
    assert _post(place, place.team.president, "/api/settings", body).status_code == 200


def test_assets_need_a_session(client: TestClient) -> None:
    assert client.get("/api/assets").status_code == 401
    assert client.post("/api/assets", json={}).status_code in (401, 403)


def test_a_purchase_creates_its_expense_and_follows_it(office: Office, app_engine: Engine) -> None:
    team = office.team
    # Par défaut, la finance et le Président gèrent : ni l'employé ni le responsable.
    for sub in (team.employee, office.head):
        assert _post(office, sub, "/api/assets", _laptop(office)).status_code == 403
    created = _post(office, team.finance, "/api/assets", _laptop(office))
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "pending"
    expense = created.json()["expense_id"]
    with app_engine.connect() as c:
        amount = c.execute(
            text("SELECT amount_xaf FROM jini.expenses WHERE id = :e"), {"e": expense}
        ).scalar_one()
    assert amount == 450000
    # La dépense suit le circuit 5.3 ; approuvée, le bien est confirmé.
    assert office.act(office.head, expense, "approve").status_code == 200
    listed = _get(office, team.finance).json()["assets"][0]
    assert listed["status"] == "confirmed" and listed["value_xaf"] == "450000"


def test_a_refused_purchase_cancels_the_asset(office: Office) -> None:
    created = _post(office, office.team.finance, "/api/assets", _laptop(office)).json()
    assert (
        office.act(office.head, created["expense_id"], "reject", "Pas de budget").status_code == 200
    )
    listed = _get(office, office.team.finance).json()["assets"][0]
    assert listed["status"] == "cancelled" and listed["can_manage"] is False


def test_the_president_widens_who_declares(office: Office) -> None:
    team = office.team
    gift = {
        "name": "Imprimante offerte",
        "category": "Informatique",
        "department_id": office.ops,
        "origin": "donation",
        "acquired_on": "2026-11-12",
        "rationale": "Don d'un partenaire",
        "value": "80000",
        "assignee_id": None,
    }
    _set_mode(office, "everyone_declares")
    declared = _post(office, team.employee, "/api/assets", gift)
    assert declared.status_code == 201, declared.text
    assert declared.json()["status"] == "pending"
    asset = declared.json()["id"]
    # L'employé voit sa déclaration, ne la gère pas et ne la confirme pas.
    mine = _get(office, team.employee).json()
    assert [a["id"] for a in mine["assets"]] == [asset] and mine["assets"][0]["can_manage"] is False
    assert _post(office, team.employee, f"/api/assets/{asset}/confirm").status_code == 403
    assert _get(office, office.other).json()["assets"] == []  # hors périmètre
    confirmed = _post(office, team.finance, f"/api/assets/{asset}/confirm")
    assert confirmed.status_code == 200 and confirmed.json()["status"] == "confirmed"
    # Mode « responsables » : le responsable gère les biens de son pôle.
    _set_mode(office, "department_heads")
    assert _post(office, office.head, "/api/assets", {**gift, "name": "Chaise"}).status_code == 201
    assert _post(office, team.employee, "/api/assets", gift).status_code == 403


def test_states_and_assignee(office: Office, app_engine: Engine) -> None:
    team = office.team
    gift = {
        "name": "Téléphone de service",
        "category": "Téléphonie",
        "origin": "donation",
        "acquired_on": "2026-11-12",
        "rationale": "Astreinte",
        "value": "120000",
    }
    asset = _post(office, team.finance, "/api/assets", gift).json()["id"]
    employee = team.user_id(app_engine, team.employee)
    assigned = _post(
        office, team.finance, f"/api/assets/{asset}/assignee", {"assignee_id": employee}
    )
    assert assigned.status_code == 200
    # L'attributaire voit son bien, sans le gérer.
    seen = _get(office, team.employee).json()["assets"]
    assert seen[0]["mine"] is True and seen[0]["can_manage"] is False
    assert (
        _post(office, team.employee, f"/api/assets/{asset}/state", {"state": "good"}).status_code
        == 403
    )
    out = _post(office, team.finance, f"/api/assets/{asset}/state", {"state": "out_of_service"})
    assert _code(out) == "asset_state_refused"  # pourquoi obligatoire
    sold = {"state": "sold", "reason": "Vendu à l'employé"}
    assert _post(office, team.finance, f"/api/assets/{asset}/state", sold).json()["state"] == "sold"
    again = _post(office, team.finance, f"/api/assets/{asset}/state", {"state": "good"})
    assert _code(again) == "asset_state_refused"  # vendu : définitif
    # Départ : le bien attribué apparaît dans la liste à réattribuer.
    client, _ = team.as_(team.president)
    listed = client.get(f"/api/people/{employee}/departure").json()
    assert "Téléphone de service" in [i["label"] for i in listed["assets"]]


def test_asset_tables_are_append_only(app_engine: Engine, migrated_db: None) -> None:
    for statement in (
        "UPDATE jini.assets SET value_xaf = 1",
        "DELETE FROM jini.asset_states",
        "DELETE FROM jini.asset_assignments",
    ):
        with pytest.raises(Exception, match="permission denied"), app_engine.begin() as c:
            c.execute(text(statement))
