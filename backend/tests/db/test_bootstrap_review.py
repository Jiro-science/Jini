"""Confirmation et contestation de l'initialisation par les routes (#16, 2e partie, ADR-0022).

Permissions, périmètre (404 hors du Président et des fondateurs du fichier), accès non
authentifié, passkey et authentification récente (RG-22), CSRF, audit et alerte.
"""

import uuid
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.bootstrap.execute import Outcome, execute
from jini.bootstrap.plan import Plan, parse_plan
from jini.config import Settings
from jini.mail import MemorySender

from .bootstrap_support import FakeAccounts, bootstrap_file
from .fake_oidc_provider import FakeOidcProvider
from .login_support import Clock, _sign_in

PASSKEY = ["user", "mfa"]
TOTP = ["pwd", "otp", "mfa"]


class Seeded:
    def __init__(self, plan: Plan, accounts: FakeAccounts, outcome: Outcome) -> None:
        self.plan, self.accounts, self.outcome = plan, accounts, outcome

    def sub(self, index: int) -> str:
        """0 : Présidente fondatrice ; 1 : fondateur ; 2 : finance ; 3 : admin fondateur."""
        return self.accounts.subjects[self.plan.people[index].email]


@pytest.fixture
def seeded(bootstrap_clean: None, app_engine: Engine, settings: Settings, clock: Clock) -> Seeded:
    plan = parse_plan(bootstrap_file(uuid.uuid4().hex[:8]), date(2026, 11, 15))
    accounts = FakeAccounts()
    outcome = execute(
        plan, engine=app_engine, accounts=accounts, sender=MemorySender(settings), clock=clock
    )
    return Seeded(plan, accounts, outcome)


@pytest.fixture
def mails(application: Any, settings: Settings) -> MemorySender:
    sender = MemorySender(settings)
    application.state.mail_sender = sender
    return sender


def _login(
    client: TestClient, idp: FakeOidcProvider, clock: Clock, sub: str, amr: list[str] = PASSKEY
) -> dict[str, str]:
    claims = {"amr": amr, "auth_time": int(clock.now.timestamp())}
    assert _sign_in(client, idp, sub, claims=claims).status_code == 302
    return {"X-CSRF-Token": client.get("/api/auth/session").json()["csrf_token"]}


def _code(response: Any) -> str:
    return str(response.json()["detail"]["code"])


def _confirm(client: TestClient, csrf: dict[str, str], run_id: uuid.UUID) -> Any:
    return client.post("/api/bootstrap/review/confirm", json={"run_id": str(run_id)}, headers=csrf)


def test_routes_refuse_unauthenticated_access(client: TestClient) -> None:
    assert client.get("/api/bootstrap/review").status_code == 401
    for action in ("confirm", "contest"):
        body = {"run_id": str(uuid.uuid4()), "reason": "motif"}
        assert client.post(f"/api/bootstrap/review/{action}", json=body).status_code == 401


@pytest.mark.parametrize("index", [2, 3], ids=["finance", "admin-fondateur"])
def test_only_president_and_founders_see_the_run(
    client: TestClient, idp: FakeOidcProvider, clock: Clock, seeded: Seeded, index: int
) -> None:
    csrf = _login(client, idp, clock, seeded.sub(index))
    response = client.get("/api/bootstrap/review")
    assert response.status_code == 404
    assert client.get("/api/me").json()["bootstrap_review_pending"] is False
    # Passe d'attaque : répondre directement par l'API, avec le bon identifiant, est refusé.
    run_id = str(seeded.outcome.run_id)
    assert _confirm(client, csrf, seeded.outcome.run_id).status_code == 404
    contest = {"run_id": run_id, "reason": "tentative hors périmètre"}
    assert (
        client.post("/api/bootstrap/review/contest", json=contest, headers=csrf).status_code == 404
    )


def test_outsider_gets_not_found(
    client: TestClient, idp: FakeOidcProvider, clock: Clock, seeded: Seeded, create_user: Any
) -> None:
    _login(client, idp, clock, create_user())
    assert client.get("/api/bootstrap/review").status_code == 404


def test_passkey_is_required_even_with_pending_rights(
    client: TestClient, idp: FakeOidcProvider, clock: Clock, seeded: Seeded
) -> None:
    csrf = _login(client, idp, clock, seeded.sub(0), amr=TOTP)
    response = client.get("/api/bootstrap/review")
    assert response.status_code == 403 and _code(response) == "passkey_required"
    response = _confirm(client, csrf, seeded.outcome.run_id)
    assert response.status_code == 403 and _code(response) == "passkey_required"


def test_reviewer_sees_what_was_created(
    client: TestClient, idp: FakeOidcProvider, clock: Clock, seeded: Seeded
) -> None:
    _login(client, idp, clock, seeded.sub(0))
    assert client.get("/api/me").json()["bootstrap_review_pending"] is True

    body = client.get("/api/bootstrap/review").json()

    assert body["run_id"] == str(seeded.outcome.run_id)
    assert body["file_sha256"] == seeded.plan.file_sha256.hex()
    assert (body["status"], body["my_review"], body["can_review"]) == ("pending", None, True)
    emails = {p["email"] for p in body["people"]}
    assert emails == {p.email for p in seeded.plan.people}
    president = next(p for p in body["people"] if p["email"] == seeded.plan.people[0].email)
    assert president["functions"] == [
        {
            "function": "president",
            "department": seeded.plan.people[0].functions[0].department,
            "since": "2024-03-01",
        }
    ]
    assert president["capacities"] == [{"capacity": "founder", "since": "2023-01-15"}]


def test_confirmation_needs_csrf_and_recent_authentication(
    client: TestClient, idp: FakeOidcProvider, clock: Clock, seeded: Seeded
) -> None:
    csrf = _login(client, idp, clock, seeded.sub(0))
    assert _confirm(client, {}, seeded.outcome.run_id).status_code == 403

    clock.advance(minutes=10)
    response = _confirm(client, csrf, seeded.outcome.run_id)
    assert response.status_code == 403 and _code(response) == "reauthentication_required"


def test_president_and_founder_confirm_then_rights_open(
    client: TestClient,
    idp: FakeOidcProvider,
    clock: Clock,
    seeded: Seeded,
    app_engine: Engine,
    mails: MemorySender,
) -> None:
    run_id = seeded.outcome.run_id
    csrf = _login(client, idp, clock, seeded.sub(0))
    first = _confirm(client, csrf, run_id)
    assert first.status_code == 200
    assert (first.json()["status"], first.json()["my_review"]) == ("pending", "confirmed")
    assert client.get("/api/me").json()["functions"] == []
    again = _confirm(client, csrf, run_id)
    assert again.status_code == 409 and _code(again) == "bootstrap_review_refused"

    csrf = _login(client, idp, clock, seeded.sub(1))
    second = _confirm(client, csrf, run_id)
    assert second.json()["status"] == "confirmed"

    _login(client, idp, clock, seeded.sub(0))
    me = client.get("/api/me").json()
    assert (me["functions"], me["capacities"]) == (["president"], ["founder"])
    assert me["bootstrap_review_pending"] is False
    assert mails.sent == []

    with app_engine.connect() as c:
        actions = c.execute(
            text(
                "SELECT action, actor_id, after->>'status' FROM jini.audit_events "
                "WHERE resource_id = :r AND action = 'bootstrap.confirmed' ORDER BY sequence"
            ),
            {"r": run_id},
        ).all()
    assert [row[2] for row in actions] == ["pending", "confirmed"]
    assert all(row[1] is not None for row in actions)


def test_contestation_blocks_and_alerts_everyone_without_data(
    client: TestClient,
    idp: FakeOidcProvider,
    clock: Clock,
    seeded: Seeded,
    app_engine: Engine,
    mails: MemorySender,
) -> None:
    run_id = seeded.outcome.run_id
    csrf = _login(client, idp, clock, seeded.sub(1))
    short = client.post(
        "/api/bootstrap/review/contest", json={"run_id": str(run_id), "reason": " a "}, headers=csrf
    )
    assert short.status_code == 422

    reason = "La fonction finance ne revient pas à cette personne"
    response = client.post(
        "/api/bootstrap/review/contest",
        json={"run_id": str(run_id), "reason": reason},
        headers=csrf,
    )

    assert response.status_code == 200
    assert (response.json()["status"], response.json()["can_review"]) == ("contested", False)
    assert sorted(m.recipients[0] for m in mails.sent) == sorted(
        p.email for p in seeded.plan.people
    )
    for message in mails.sent:
        assert "contestée" in message.subject
        for person in seeded.plan.people:
            assert person.family_name not in message.text
    assert client.get("/api/bootstrap/review").status_code == 404
    assert client.get("/api/me").json()["bootstrap_review_pending"] is False
    with app_engine.connect() as c:
        rationale = c.execute(
            text(
                "SELECT rationale FROM jini.audit_events "
                "WHERE resource_id = :r AND action = 'bootstrap.contested'"
            ),
            {"r": run_id},
        ).scalar_one()
    assert rationale == reason


def test_answer_for_another_run_is_refused(
    client: TestClient, idp: FakeOidcProvider, clock: Clock, seeded: Seeded
) -> None:
    csrf = _login(client, idp, clock, seeded.sub(0))
    assert _confirm(client, csrf, uuid.uuid4()).status_code == 404
