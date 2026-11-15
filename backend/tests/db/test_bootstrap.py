"""Initialisation sur la base de test (ticket #16, ADR-0022, RG-35, D34, D48).

Zitadel est remplacé par un faux (`FakeAccounts`) ; les mails restent en mémoire.
"""

import json
import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from jini.audit.verify import verify_chain
from jini.bootstrap.execute import BootstrapRefusedError, Outcome, execute, start_of
from jini.bootstrap.plan import Plan, parse_plan
from jini.config import Settings
from jini.identity.permissions import roles_of
from jini.identity.roles import Capacity, Function
from jini.mail import MemorySender

from .bootstrap_support import FakeAccounts, bootstrap_file

INSTANT = datetime(2026, 11, 15, 9, 0, tzinfo=UTC)


@pytest.fixture
def plan(bootstrap_clean: None) -> Plan:
    return parse_plan(bootstrap_file(uuid.uuid4().hex[:8]), date(2026, 11, 15))


def _run(
    plan: Plan, app_engine: Engine, settings: Settings, accounts: FakeAccounts
) -> tuple[Outcome, MemorySender]:
    sender = MemorySender(settings)
    outcome = execute(
        plan, engine=app_engine, accounts=accounts, sender=sender, clock=lambda: INSTANT
    )
    return outcome, sender


def _user_id(app_engine: Engine, accounts: FakeAccounts, email: str) -> uuid.UUID:
    with app_engine.connect() as c:
        return c.execute(
            text("SELECT id FROM jini.users WHERE idp_subject = :s"),
            {"s": accounts.subjects[email]},
        ).scalar_one()


def _review(
    app_engine: Engine, run_id: uuid.UUID, user_id: uuid.UUID, reason: str | None = None
) -> None:
    with app_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.bootstrap_reviews (run_id, user_id, outcome, reason, "
                "reviewed_at) "
                "VALUES (:r, :u, :o, :reason, now())"
            ),
            {
                "r": run_id,
                "u": user_id,
                "o": "contested" if reason else "confirmed",
                "reason": reason,
            },
        )


def _roles(app_engine: Engine, user_id: uuid.UUID) -> tuple[set[Function], set[Capacity]]:
    with Session(app_engine) as db:
        roles = roles_of(db, user_id, INSTANT)
    return set(roles.functions), set(roles.capacities)


def test_execution_creates_accounts_roles_and_invitations(
    plan: Plan, app_engine: Engine, settings: Settings
) -> None:
    accounts = FakeAccounts()
    outcome, sender = _run(plan, app_engine, settings, accounts)

    assert (outcome.accounts_created, outcome.accounts_reused) == (4, 0)
    assert (outcome.invitations_sent, outcome.invitations_failed) == (4, 0)
    assert sorted(m.recipients[0] for m in sender.sent) == sorted(p.email for p in plan.people)
    assert all("code=AB12CD" in m.text for m in sender.sent)

    president = plan.people[0]
    with app_engine.connect() as c:
        row = c.execute(
            text(
                "SELECT f.function, f.started_at, d.name, p.given_name, p.email "
                "FROM jini.function_assignments f "
                "JOIN jini.departments d ON d.id = f.department_id "
                "JOIN jini.person_profiles p ON p.user_id = f.user_id "
                "WHERE f.bootstrap_run_id = :r AND f.function = 'president'"
            ),
            {"r": outcome.run_id},
        ).one()
        digest = c.execute(
            text("SELECT file_sha256 FROM jini.bootstrap_runs WHERE id = :r"), {"r": outcome.run_id}
        ).scalar_one()
    assert row.started_at == start_of(date(2024, 3, 1))
    assert (row.name, row.given_name, row.email) == (
        president.functions[0].department,
        "Awa",
        president.email,
    )
    assert bytes(digest) == plan.file_sha256


def test_rights_wait_for_president_and_founder_confirmation(
    plan: Plan, app_engine: Engine, settings: Settings
) -> None:
    accounts = FakeAccounts()
    outcome, _ = _run(plan, app_engine, settings, accounts)
    president, founder, finance, admin = (
        _user_id(app_engine, accounts, p.email) for p in plan.people
    )

    assert _roles(app_engine, president) == (set(), set())
    assert _roles(app_engine, finance) == (set(), set())

    _review(app_engine, outcome.run_id, president)
    assert _roles(app_engine, finance) == (set(), set())
    # L'administrateur technique ne compte pas comme fondateur qui confirme.
    _review(app_engine, outcome.run_id, admin)
    assert _roles(app_engine, finance) == (set(), set())

    _review(app_engine, outcome.run_id, founder)
    assert _roles(app_engine, president) == ({Function.PRESIDENT}, {Capacity.FOUNDER})
    assert _roles(app_engine, finance) == ({Function.FINANCE}, set())
    assert _roles(app_engine, admin) == ({Function.TECH_ADMIN}, {Capacity.FOUNDER})


def test_contested_run_never_grants_rights_and_allows_a_new_one(
    plan: Plan, app_engine: Engine, settings: Settings
) -> None:
    accounts = FakeAccounts()
    first, _ = _run(plan, app_engine, settings, accounts)
    president = _user_id(app_engine, accounts, plan.people[0].email)
    founder = _user_id(app_engine, accounts, plan.people[1].email)

    with pytest.raises(BootstrapRefusedError):
        _run(plan, app_engine, settings, accounts)

    _review(app_engine, first.run_id, founder, reason="Le pôle finance manque une personne")
    _review(app_engine, first.run_id, president)
    assert _roles(app_engine, president) == (set(), set())

    # Une nouvelle exécution retrouve les comptes ; les anciens activés ne sont pas réinvités.
    accounts.activated.add(accounts.subjects[plan.people[0].email])
    second, sender = _run(plan, app_engine, settings, accounts)
    assert second.run_id != first.run_id
    assert (second.accounts_created, second.accounts_reused) == (0, 4)
    assert second.invitations_sent == 3
    assert plan.people[0].email not in {m.recipients[0] for m in sender.sent}


def test_confirmed_run_blocks_any_new_execution(
    plan: Plan, app_engine: Engine, settings: Settings
) -> None:
    accounts = FakeAccounts()
    outcome, _ = _run(plan, app_engine, settings, accounts)
    _review(app_engine, outcome.run_id, _user_id(app_engine, accounts, plan.people[0].email))
    _review(app_engine, outcome.run_id, _user_id(app_engine, accounts, plan.people[1].email))

    with pytest.raises(BootstrapRefusedError):
        _run(plan, app_engine, settings, accounts)


def test_failed_invitation_is_counted_without_undoing_the_run(
    plan: Plan, app_engine: Engine, settings: Settings
) -> None:
    accounts = FakeAccounts()
    for person in plan.people[:2]:
        accounts.broken_invitations.add(accounts.ensure_person("", "", person.email))

    outcome, _ = _run(plan, app_engine, settings, accounts)

    assert (outcome.invitations_sent, outcome.invitations_failed) == (2, 2)
    with app_engine.connect() as c:
        count = c.execute(
            text("SELECT count(*) FROM jini.bootstrap_runs WHERE id = :r"), {"r": outcome.run_id}
        ).scalar_one()
    assert count == 1


def test_audit_holds_identifiers_only_and_chain_verifies(
    plan: Plan, app_engine: Engine, settings: Settings
) -> None:
    accounts = FakeAccounts()
    outcome, _ = _run(plan, app_engine, settings, accounts)

    with app_engine.connect() as c:
        rows = c.execute(
            text(
                "SELECT action, after, rationale FROM jini.audit_events "
                "WHERE occurred_at >= :t AND (resource_id = :r OR after->>'bootstrap_run_id' = :rs)"
            ),
            {"t": INSTANT, "r": outcome.run_id, "rs": str(outcome.run_id)},
        ).all()
        result = verify_chain(c, "audit")
    actions = [row.action for row in rows]
    assert actions.count("bootstrap.executed") == 1
    assert actions.count("function_assignment.created") == 3
    assert actions.count("capacity_assignment.created") == 3
    assert actions.count("account.invited") == 4
    dumped = json.dumps([row.after for row in rows]) + " ".join(r.rationale or "" for r in rows)
    for person in plan.people:
        assert person.email not in dumped
        assert person.family_name not in dumped
    executed = next(row.after for row in rows if row.action == "bootstrap.executed")
    assert executed["file_sha256"] == plan.file_sha256.hex()
    assert result.ok, result.reason
    # Ancrage immédiat demandé dans la même transaction (SPEC §3.4, ADR-0025).
    with app_engine.connect() as c:
        reasons = (
            c.execute(
                text("SELECT reason FROM jini.anchor_requests WHERE requested_at >= :t"),
                {"t": INSTANT},
            )
            .scalars()
            .all()
        )
    assert "bootstrap.executed" in reasons


def test_run_and_reviews_are_append_only(
    plan: Plan, app_engine: Engine, settings: Settings
) -> None:
    accounts = FakeAccounts()
    outcome, _ = _run(plan, app_engine, settings, accounts)
    president = _user_id(app_engine, accounts, plan.people[0].email)
    _review(app_engine, outcome.run_id, president)

    for statement in (
        "UPDATE jini.bootstrap_runs SET executed_at = now()",
        "DELETE FROM jini.bootstrap_runs",
        "UPDATE jini.bootstrap_reviews SET outcome = 'contested', reason = 'x'",
        "DELETE FROM jini.bootstrap_reviews",
    ):
        with pytest.raises(DBAPIError, match="permission denied"), app_engine.begin() as c:
            c.execute(text(statement))


def test_review_rules_enforced_by_the_database(
    plan: Plan, app_engine: Engine, settings: Settings
) -> None:
    accounts = FakeAccounts()
    outcome, _ = _run(plan, app_engine, settings, accounts)
    president = _user_id(app_engine, accounts, plan.people[0].email)

    with pytest.raises(IntegrityError), app_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.bootstrap_reviews (run_id, user_id, outcome, reviewed_at) "
                "VALUES (:r, :u, 'contested', now())"
            ),
            {"r": outcome.run_id, "u": president},
        )
    _review(app_engine, outcome.run_id, president)
    with pytest.raises(IntegrityError):
        _review(app_engine, outcome.run_id, president)
