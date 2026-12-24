"""Prêts à l'entreprise (SPEC §6.B) : associés et tiers, remboursements, périmètre, ajout seul.
Noms inventés."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.capital.service import make_effective, objection_period

from .capital_support import Team, _act, _code, _propose, _register, _subscription, together


def _post(team: Team, sub: str, path: str, body: Any) -> Any:
    client, csrf = team.as_(sub)
    return client.post(path, json=body, headers=csrf)


def _get(team: Team, sub: str) -> Any:
    client, _ = team.as_(sub)
    return client.get("/api/loans")


THIRD = {
    "lender_kind": "third_party",
    "lender_name": "Eve Supposée",
    "amount": "1000000",
    "granted_on": "2025-06-01",
    "monthly_interest_rate": "5",
    "rationale": "Trésorerie du lancement",
}


def test_loans_need_a_session(client: TestClient) -> None:
    assert client.get("/api/loans").status_code == 401
    assert client.post("/api/loans", json={}).status_code in (401, 403)


def test_finance_records_loans_and_repayments(team: Team, migrator_engine: Engine) -> None:
    assert _post(team, team.president, "/api/loans", THIRD).status_code == 403
    created = _post(team, team.finance, "/api/loans", THIRD)
    assert created.status_code == 201, created.text
    loan = created.json()
    assert loan["lender"] == "Eve Supposée" and loan["outstanding_xaf"] == "1000000"
    path = f"/api/loans/{loan['id']}/repayments"
    base = {"paid_on": "2025-07-01", "rationale": "Échéance de juillet"}
    interest = _post(team, team.finance, path, {**base, "kind": "interest", "amount": "50000"})
    assert interest.json()["outstanding_xaf"] == "1000000"  # les intérêts ne réduisent rien
    principal = _post(team, team.finance, path, {**base, "kind": "principal", "amount": "400000"})
    assert principal.json()["outstanding_xaf"] == "600000"
    assert principal.json()["interest_paid_xaf"] == "50000"
    # Rembourser trop, à quatre au même instant : un seul remboursement tient dans le reste dû.
    most = {**base, "kind": "principal", "amount": "350000"}
    other = _post(team, team.finance, "/api/loans", THIRD).json()["id"]
    sent = together(lambda: _post(team, team.finance, f"/api/loans/{other}/repayments", most))
    assert sorted(r.status_code for r in sent) == [201, 201, 409, 409]
    too_much = _post(team, team.finance, path, {**base, "kind": "principal", "amount": "600001"})
    assert too_much.status_code == 409 and _code(too_much) == "repayment_refused"
    early = _post(
        team,
        team.finance,
        path,
        {**base, "paid_on": "2025-05-01", "kind": "interest", "amount": "1"},
    )
    assert _code(early) == "repayment_date_refused"
    # Le journal ne garde jamais le nom d'un tiers.
    with migrator_engine.begin() as c:
        leaked = c.execute(
            text("SELECT count(*) FROM jini.audit_events WHERE after::text LIKE '%Supposée%'")
        ).scalar()
    assert leaked == 0


def test_lender_shape_is_checked(team: Team, app_engine: Engine) -> None:
    for wrong in (
        {**THIRD, "lender_name": ""},
        {**THIRD, "lender_kind": "shareholder"},  # ni associé désigné, et un nom de tiers
        {**THIRD, "maturity_on": "2025-01-01"},  # échéance avant le prêt
        {**THIRD, "rationale": "x"},
    ):
        assert _post(team, team.finance, "/api/loans", wrong).status_code == 422
    future = _post(team, team.finance, "/api/loans", {**THIRD, "granted_on": "2099-01-01"})
    assert _code(future) == "loan_in_future"


def test_each_sees_its_scope(
    team: Team, app_engine: Engine, migrator_engine: Engine, settings: Any
) -> None:
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name) "
                "SELECT id, 'Ali', 'Associé' FROM jini.users WHERE idp_subject = :s "
                "ON CONFLICT (user_id) DO NOTHING"
            ),
            {"s": team.associate},
        )
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    # Un associé n'en est un qu'avec des actions effectives (RG-02).
    period = objection_period(settings.capital_objection_days)
    _act(team, team.president, _propose(team, _subscription(associate)).json()["id"], "validate")
    make_effective(app_engine, team.clock.now + period.initial, period)
    own = {**THIRD, "lender_kind": "shareholder", "shareholder_id": associate, "lender_name": None}
    assert _post(team, team.finance, "/api/loans", own).status_code == 201
    assert _post(team, team.finance, "/api/loans", THIRD).status_code == 201
    assert len(_get(team, team.founder).json()["loans"]) == 2
    assert len(_get(team, team.president).json()["loans"]) == 2
    # L'associé ne voit que son prêt, sans le formulaire.
    mine = _get(team, team.associate).json()
    assert [loan["mine"] for loan in mine["loans"]] == [True] and mine["can_manage"] is False
    assert _get(team, team.employee).status_code == 403


def test_loans_are_append_only(team: Team, app_engine: Engine) -> None:
    _post(team, team.finance, "/api/loans", THIRD)
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.company_loans SET amount_xaf = 1",
            "DELETE FROM jini.company_loans",
            "DELETE FROM jini.loan_repayments",
        ):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(statement))
            c.rollback()
