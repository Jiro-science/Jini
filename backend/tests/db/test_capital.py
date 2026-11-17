"""Registre du capital et circuit 5.2 par l'API (#84) : permissions, périmètre, circuit complet,
effet après le délai, répartition, refus et opposition motivés, chaîne « capital », ajout seul.

Le Président, la finance et un fondateur sont des comptes de test ; un associé extérieur aussi.
"""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from jini.audit.verify import verify_chain
from jini.capital.service import make_effective, objection_period
from jini.identity.roles import Capacity, Function

from .fake_oidc_provider import FakeOidcProvider
from .login_support import Clock, _sign_in

PASSKEY = ["user", "mfa"]


@pytest.fixture
def clean_capital(migrator_engine: Engine, migrated_db: None) -> Iterator[None]:
    def wipe() -> None:
        with migrator_engine.begin() as c:
            for table in (
                "capital_movement_events",
                "capital_movement_files",
                "capital_movements",
                "shareholders",
            ):
                c.execute(text(f"DELETE FROM jini.{table}"))  # noqa: S608 (nom fixe)
            c.execute(text("DELETE FROM jini.anchor_requests"))

    wipe()
    yield
    wipe()


class Team:
    """Comptes de test et un client par personne."""

    def __init__(
        self, application: Any, idp: FakeOidcProvider, clock: Clock, create_user: Any, assign: Any
    ) -> None:
        self.application, self.idp, self.clock = application, idp, clock
        self.president = create_user()
        self.finance = create_user()
        self.founder = create_user()
        self.associate = create_user()
        self.employee = create_user()
        assign(self.president, function=Function.PRESIDENT)
        assign(self.finance, function=Function.FINANCE)
        assign(self.founder, capacity=Capacity.FOUNDER)
        assign(self.associate, capacity=Capacity.EXTERNAL_SHAREHOLDER)
        assign(self.employee, function=Function.EMPLOYEE)
        self.clients: dict[str, tuple[TestClient, dict[str, str]]] = {}

    def as_(self, sub: str) -> tuple[TestClient, dict[str, str]]:
        if sub not in self.clients:
            client = TestClient(
                self.application, base_url="https://jini.test", follow_redirects=False
            )
            claims = {"amr": PASSKEY, "auth_time": int(self.clock.now.timestamp())}
            assert _sign_in(client, self.idp, sub, claims=claims).status_code == 302
            csrf = client.get("/api/auth/session").json()["csrf_token"]
            self.clients[sub] = (client, {"X-CSRF-Token": csrf})
        return self.clients[sub]

    def user_id(self, engine: Engine, sub: str) -> str:
        with engine.connect() as c:
            return str(
                c.execute(
                    text("SELECT id FROM jini.users WHERE idp_subject = :s"), {"s": sub}
                ).scalar_one()
            )


@pytest.fixture
def team(
    application: Any,
    idp: FakeOidcProvider,
    clock: Clock,
    create_user: Any,
    assign: Any,
    clean_capital: None,
) -> Team:
    return Team(application, idp, clock, create_user, assign)


def _register(team: Team, engine: Engine, sub: str, kind: str) -> str:
    client, csrf = team.as_(team.finance)
    response = client.post(
        "/api/capital/shareholders",
        json={"user_id": team.user_id(engine, sub), "kind": kind},
        headers=csrf,
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _subscription(shareholder: str, shares: int = 100, amount: str = "1000000") -> dict[str, Any]:
    return {
        "type": "subscription",
        "shareholder_id": shareholder,
        "shares": shares,
        "unit_price": "10000",
        "currency": "XAF",
        "amount_original": amount,
        "due_date": "2027-03-31",
        "occurred_on": "2026-11-01",
        "rationale": "Souscription initiale de l'associé",
    }


def _propose(team: Team, body: dict[str, Any], sub: str | None = None) -> Any:
    client, csrf = team.as_(sub or team.finance)
    return client.post("/api/capital/movements", json=body, headers=csrf)


def _act(team: Team, sub: str, movement: str, action: str, reason: str | None = None) -> Any:
    client, csrf = team.as_(sub)
    body = {"reason": reason} if reason is not None else None
    return client.post(f"/api/capital/movements/{movement}/{action}", json=body, headers=csrf)


def _view(team: Team, sub: str) -> Any:
    client, _ = team.as_(sub)
    return client.get("/api/capital")


def _code(response: Any) -> str | None:
    detail = response.json().get("detail")
    return detail.get("code") if isinstance(detail, dict) else None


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
    assert make_effective(app_engine, team.clock.now + period - timedelta(seconds=1), period) == 0
    assert make_effective(app_engine, team.clock.now + period, period) == 1
    view = _view(team, team.president).json()
    assert view["total_shares"] == 100
    [line] = view["positions"]
    assert line["shareholder_id"] == associate and line["percent"] == "100.00"
    assert line["subscribed_xaf"] == "1000000" and line["remaining_xaf"] == "1000000"
    with migrator_engine.connect() as c:
        reasons = c.execute(text("SELECT reason FROM jini.anchor_requests")).scalars().all()
        assert verify_chain(c, "capital").ok
    assert sorted(set(reasons)) == ["capital_movement.effective", "capital_movement.validated"]


def test_validation_requires_recent_authentication(team: Team, app_engine: Engine) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    movement = _propose(team, _subscription(associate)).json()["id"]
    team.as_(team.president)
    team.clock.advance(minutes=6)
    refused = _act(team, team.president, movement, "validate")
    assert refused.status_code == 403 and _code(refused) == "reauthentication_required"


def test_opposition_suspends_and_needs_a_reason(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    movement = _propose(team, _subscription(associate)).json()["id"]
    assert _act(team, team.founder, movement, "oppose", "x").status_code == 422
    # Pas d'opposition avant la validation.
    assert _act(team, team.founder, movement, "oppose", "Prix contestable").status_code == 403
    _act(team, team.president, movement, "validate")
    assert (
        _act(team, team.finance, movement, "oppose", "Je ne suis pas fondateur").status_code == 403
    )
    opposed = _act(team, team.founder, movement, "oppose", "Prix contestable")
    assert opposed.status_code == 200 and opposed.json()["status"] == "suspended"
    period = objection_period(settings.capital_objection_days)
    assert make_effective(app_engine, team.clock.now + 2 * period, period) == 0


def test_rejection_needs_a_reason_and_is_final(team: Team, app_engine: Engine) -> None:
    associate = _register(team, app_engine, team.associate, "external_shareholder")
    movement = _propose(team, _subscription(associate)).json()["id"]
    assert _act(team, team.president, movement, "reject", "  ").status_code == 422
    rejected = _act(team, team.president, movement, "reject", "Montant différent du justificatif")
    assert rejected.json()["status"] == "rejected"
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
    make_effective(app_engine, team.clock.now + period, period)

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
    make_effective(app_engine, team.clock.now + period, period)
    assert _view(team, team.associate).status_code == 200


def test_transfer_cannot_exceed_the_sellers_effective_shares(
    team: Team, app_engine: Engine, settings: Any
) -> None:
    seller = _register(team, app_engine, team.associate, "external_shareholder")
    buyer = _register(team, app_engine, team.founder, "founder")
    transfer = {
        **_subscription(buyer, shares=10),
        "type": "share_transfer",
        "from_shareholder_id": seller,
        "due_date": None,
    }
    refused = _propose(team, transfer)
    assert refused.status_code == 422 and _code(refused) == "insufficient_shares"
    movement = _propose(team, _subscription(seller)).json()["id"]
    _act(team, team.president, movement, "validate")
    period = objection_period(settings.capital_objection_days)
    make_effective(app_engine, team.clock.now + period, period)
    assert _propose(team, transfer).status_code == 201
