"""Registre du capital et circuit 5.2 par l'API (#84) : permissions, périmètre, circuit complet,
effet après le délai, répartition, refus et opposition motivés, chaîne « capital », ajout seul.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from jini.audit.verify import verify_chain
from jini.capital.service import make_effective, objection_period
from jini.dates import local_day
from jini.identity.roles import Capacity, Function

from .capital_support import Team, _act, _code, _propose, _register, _subscription, _view


def test_routes_refuse_unauthenticated_access(client: TestClient) -> None:
    assert client.get("/api/capital").status_code == 401
    assert client.post("/api/capital/movements", json={}).status_code == 401
    assert client.post("/api/capital/shareholders", json={}).status_code == 401


def test_employee_sees_no_capital(team: Team, app_engine: Engine) -> None:
    assert _view(team, team.employee).status_code == 403


def test_full_circuit_until_effective(
    team: Team, app_engine: Engine, migrator_engine: Engine, settings: Any
) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    created = _propose(team, _subscription(associate))
    assert created.status_code == 201, created.text
    movement = created.json()["id"]
    assert created.json()["blocked"] is False

    # Ni la finance (auteur), ni le fondateur ne valident ; le Président oui.
    assert _act(team, team.finance, movement, "validate").status_code == 403
    assert _act(team, team.founder, movement, "validate").status_code == 403
    validated = _act(team, team.president, movement, "validate")
    assert validated.status_code == 200 and validated.json()["status"] == "validated"
    # Pas encore effectif : la répartition reste vide (RG-06).
    assert _view(team, team.president).json()["total_shares"] == 0

    # Délai écoulé : le worker le rend effectif et demande l'ancrage (RG-32).
    period = objection_period(settings.capital_objection_days)
    assert (
        make_effective(app_engine, team.clock.now + period.initial - timedelta(seconds=1), period)
        == 0
    )
    assert make_effective(app_engine, team.clock.now + period.initial, period) == 1
    view = _view(team, team.president).json()
    assert view["total_shares"] == 100
    [line] = view["positions"]
    assert line["shareholder_id"] == associate and line["percent"] == "100.00"
    assert line["subscribed_xaf"] == "1000000" and line["remaining_xaf"] == "1000000"
    assert [point["total_shares"] for point in view["history"]] == [100]
    with migrator_engine.connect() as c:
        reasons = c.execute(text("SELECT reason FROM jini.anchor_requests")).scalars().all()
        assert verify_chain(c, "capital").ok
    assert sorted(set(reasons)) == ["capital_movement.effective", "capital_movement.validated"]


def test_validation_requires_recent_authentication(team: Team, app_engine: Engine) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    movement = _propose(team, _subscription(associate)).json()["id"]
    team.as_(team.president)
    team.clock.advance(minutes=16)
    refused = _act(team, team.president, movement, "validate")
    assert refused.status_code == 403 and _code(refused) == "reauthentication_required"


def _line(team: Team, sub: str, movement: str) -> Any:
    client, _ = team.as_(sub)
    return next(m for m in client.get("/api/capital").json()["movements"] if m["id"] == movement)


def test_opposition_suspends_and_needs_a_reason(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    movement = _propose(team, _subscription(associate)).json()["id"]
    assert _act(team, team.founder, movement, "oppose", "x").status_code == 422
    # Pas d'opposition avant la validation.
    assert _act(team, team.founder, movement, "oppose", "Prix contestable").status_code == 403
    assert _line(team, team.founder, movement)["objection_until"] is None
    _act(team, team.president, movement, "validate")
    until = _line(team, team.founder, movement)["objection_until"]
    limit = team.clock.now + objection_period(settings.capital_objection_days).initial
    assert datetime.fromisoformat(until) == limit
    assert (
        _act(team, team.finance, movement, "oppose", "Je ne suis pas fondateur").status_code == 403
    )
    opposed = _act(team, team.founder, movement, "oppose", "Prix contestable")
    assert opposed.status_code == 200 and opposed.json()["status"] == "suspended"
    # La fiche dit pourquoi ; plus de date limite tant que le mouvement est suspendu.
    for sub in (team.president, team.finance):
        line = _line(team, sub, movement)
        assert line["refusal"]["reason"] == "Prix contestable"
        assert line["objection_until"] is None
    period = objection_period(settings.capital_objection_days)
    assert make_effective(app_engine, team.clock.now + 2 * period.initial, period) == 0


def test_rejection_needs_a_reason_and_is_final(team: Team, app_engine: Engine) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    movement = _propose(team, _subscription(associate)).json()["id"]
    assert _act(team, team.president, movement, "reject", "  ").status_code == 422
    rejected = _act(team, team.president, movement, "reject", "Montant différent du justificatif")
    assert rejected.json()["status"] == "rejected"
    refusal = _line(team, team.founder, movement)["refusal"]
    assert refusal["reason"] == "Montant différent du justificatif"
    assert _act(team, team.president, movement, "validate").status_code == 403


def test_president_party_is_validated_by_another_finance_member(
    team: Team, app_engine: Engine, create_user: Any, assign: Any
) -> None:
    """Le Président souscrit : il ne valide pas ; un second membre de la finance le fait."""
    president = _register(team, app_engine, team.president, "founder")
    movement = _propose(team, _subscription(president)).json()["id"]
    assert _act(team, team.president, movement, "validate").status_code == 403
    second = create_user()
    assign(second, function=Function.FINANCE)
    assert _act(team, second, movement, "validate").json()["status"] == "validated"


def test_no_eligible_validator_blocks_and_alerts(
    team: Team, app_engine: Engine, application: Any
) -> None:
    from jini.mail import MemorySender

    application.state.mail_sender = MemorySender(application.state.settings)
    president = _register(team, app_engine, team.president, "founder")
    created = _propose(team, _subscription(president))
    assert created.status_code == 201 and created.json()["blocked"] is True
    [movement] = _view(team, team.president).json()["movements"]
    assert movement["blocked"] is True


def test_only_finance_proposes_and_inputs_are_checked(team: Team, app_engine: Engine) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    assert _propose(team, _subscription(associate), team.president).status_code == 403
    assert _propose(team, _subscription(associate), team.founder).status_code == 403
    payment = {**_subscription(associate), "type": "capital_payment", "shares": 0, "due_date": None}
    assert _propose(team, payment).status_code == 422  # libération sans souscription
    unknown = _subscription("00000000-0000-0000-0000-000000000001")
    assert _code(_propose(team, unknown)) == "shareholder_unknown"
    stolen_file = {**_subscription(associate), "file_ids": ["00000000-0000-0000-0000-000000000002"]}
    assert _code(_propose(team, stolen_file)) == "file_not_found"


def test_euro_amount_is_converted_at_the_fixed_rate(team: Team, app_engine: Engine) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    body = {**_subscription(associate), "currency": "EUR", "amount_original": "1000.00"}
    body["unit_price"] = "10.00"
    _propose(team, body)
    [movement] = _view(team, team.president).json()["movements"]
    assert movement["amount_original"] == "1000.00" and movement["amount_xaf"] == "655957"


def test_external_shareholder_sees_distribution_and_own_lines_only(
    team: Team, app_engine: Engine, create_user: Any, assign: Any, settings: Any
) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    other_sub = create_user()
    assign(other_sub, capacity=Capacity.EXTERNAL_SHAREHOLDER)
    other = _register(team, app_engine, other_sub, "external_shareholder")
    period = objection_period(settings.capital_objection_days)
    for shareholder in (associate, other):
        movement = _propose(team, _subscription(shareholder)).json()["id"]
        _act(team, team.president, movement, "validate")
    make_effective(app_engine, team.clock.now + period.initial, period)

    view = _view(team, team.associate).json()
    assert view["detail"] is False and view["total_shares"] == 200
    assert {m["shareholder_id"] for m in view["movements"]} == {associate}
    lines = {p["shareholder_id"]: p for p in view["positions"]}
    assert lines[associate]["subscribed_xaf"] == "1000000"
    assert lines[other]["subscribed_xaf"] is None and lines[other]["percent"] == "50.00"
    client, _ = team.as_(team.associate)
    assert client.get("/api/capital/people").status_code == 403


def test_capital_tables_are_append_only(app_engine: Engine, migrated_db: None) -> None:
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.capital_movements SET shares = 1",
            "DELETE FROM jini.capital_movement_events",
            "UPDATE jini.shareholders SET kind = 'founder'",
        ):
            with pytest.raises(DBAPIError, match="permission"):
                c.execute(text(statement))
            c.rollback()


def test_rg02_external_shareholder_needs_an_effective_share(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    """RG-02 (ADR-0030) : l'associé extérieur sans action effective n'a aucun droit de capital ;
    le fondateur a les siens dès le départ."""
    assert _view(team, team.associate).status_code == 403
    assert _view(team, team.founder).status_code == 200
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    movement = _propose(team, _subscription(associate)).json()["id"]
    _act(team, team.president, movement, "validate")
    assert _view(team, team.associate).status_code == 403  # validé, pas encore effectif
    period = objection_period(settings.capital_objection_days)
    make_effective(app_engine, team.clock.now + period.initial, period)
    assert _view(team, team.associate).status_code == 200


def test_transfer_cannot_exceed_the_sellers_effective_shares(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    seller = _register(team, app_engine, team.associate, "external_shareholder")
    buyer = _register(team, app_engine, team.founder, "founder")
    transfer = {
        **_subscription(buyer, 10, "100000"),
        "type": "share_transfer",
        "from_shareholder_id": seller,
        "due_date": None,
    }
    refused = _propose(team, transfer)
    assert refused.status_code == 422 and _code(refused) == "insufficient_shares"
    movement = _propose(team, _subscription(seller)).json()["id"]
    _act(team, team.president, movement, "validate")
    period = objection_period(settings.capital_objection_days)
    make_effective(app_engine, team.clock.now + period.initial, period)
    assert _propose(team, transfer).status_code == 201
    # Cent actions détenues, dix déjà promises : les cessions en cours comptent (24/12/2026).
    # Sans cela, deux cessions valables séparément laissaient le cédant en négatif.
    price = {"unit_price": None, "amount_original": "1000000"}
    again = _propose(team, {**transfer, **price, "shares": 100})
    assert again.status_code == 422 and _code(again) == "shares_already_being_sold"
    last = {**transfer, **price, "shares": 90}
    with ThreadPoolExecutor(4) as pool:
        sent = list(pool.map(lambda _: _propose(team, last), range(4)))
    assert sorted(r.status_code for r in sent) == [201, 422, 422, 422]
    # Refusée, une cession libère les actions.
    won = next(r.json()["id"] for r in sent if r.status_code == 201)
    refused = _act(team, team.president, won, "reject", "Prix à revoir")
    assert refused.status_code == 200, refused.text
    assert _propose(team, last).status_code == 201


def test_a_future_date_and_a_wrong_amount_are_refused(team: Team, app_engine: Engine) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    today = local_day(team.clock.now)
    body = {**_subscription(associate, 10, "100000"), "occurred_on": today.isoformat()}
    tomorrow = (today + timedelta(days=1)).isoformat()
    assert _code(_propose(team, {**body, "occurred_on": tomorrow})) == "movement_in_future"
    for amount in ("5", "99999", "100001"):
        wrong = _propose(team, {**body, "amount_original": amount})
        assert wrong.status_code == 422 and _code(wrong) == "movement_amount_mismatch"
    assert _propose(team, body).status_code == 201
    # Sans prix, le montant reste libre.
    free = {**body, "unit_price": None, "amount_original": "5"}
    assert _propose(team, free).status_code == 201


def test_only_a_proposer_learns_who_pays_the_founder_price(team: Team, app_engine: Engine) -> None:
    _register(team, app_engine, team.founder, "founder")
    with app_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles "
                "(user_id, given_name, family_name, created_at, updated_at) "
                "VALUES (:u, 'Awa', 'Exemple', now(), now())"
            ),
            {"u": team.user_id(app_engine, team.founder)},
        )

    def kinds(sub: str) -> set[str | None]:
        client, _ = team.as_(sub)
        return {p["kind"] for p in client.get("/api/capital/people").json()["people"]}

    assert "founder" in kinds(team.finance)
    assert kinds(team.founder) == {None}
