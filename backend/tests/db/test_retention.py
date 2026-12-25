"""Conservation des données techniques : sessions et demandes de connexion (ADR-0010).

Une session terminée (ou expirée) est conservée 12 mois (réglage), puis supprimée par le rôle de
purge ; une session récente ou en cours n'est jamais touchée.
"""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.audit.verify import verify_chain
from jini.config import Settings
from jini.retention import end_expired_sessions, purge, run_retention

NOW = datetime(2027, 11, 9, 12, 0, tzinfo=UTC)


@pytest.fixture
def user(migrator_engine: Engine) -> Iterator[uuid.UUID]:
    with migrator_engine.begin() as connection:
        identifier: uuid.UUID = connection.execute(
            text("INSERT INTO jini.users (idp_subject) VALUES (:sub) RETURNING id"),
            {"sub": f"conservation-{uuid.uuid4().hex}"},
        ).scalar_one()
    yield identifier
    with migrator_engine.begin() as connection:
        connection.execute(
            text("DELETE FROM jini.sessions WHERE user_id = :id"), {"id": identifier}
        )
        connection.execute(text("DELETE FROM jini.users WHERE id = :id"), {"id": identifier})


@pytest.fixture
def create_session(migrator_engine: Engine, user: uuid.UUID) -> Callable[..., uuid.UUID]:
    def make(
        created_ago: timedelta,
        seen_ago: timedelta | None = None,
        ended_ago: timedelta | None = None,
    ) -> uuid.UUID:
        creation_time = NOW - created_ago
        with migrator_engine.begin() as connection:
            identifier: uuid.UUID = connection.execute(
                text(
                    "INSERT INTO jini.sessions (token_hash, csrf_token, user_id, created_at, "
                    "last_seen_at, expires_at, ended_at, end_reason, id_token) VALUES "
                    "(:digest, 'c', :user, :creation_time, :seen_at, :expiration, :end_time, "
                    ":reason, :id_token) RETURNING id"
                ),
                {
                    "digest": uuid.uuid4().bytes * 2,
                    "user": user,
                    "creation_time": creation_time,
                    "seen_at": NOW - (seen_ago or created_ago),
                    "expiration": creation_time + timedelta(hours=12),
                    "end_time": NOW - ended_ago if ended_ago else None,
                    "reason": "logout" if ended_ago else None,
                    "id_token": None if ended_ago else "id-token-de-test",
                },
            ).scalar_one()
        return identifier

    return make


def _id_token(migrator_engine: Engine, identifier: uuid.UUID) -> str | None:
    with migrator_engine.connect() as connection:
        value: str | None = connection.execute(
            text("SELECT id_token FROM jini.sessions WHERE id = :id"), {"id": identifier}
        ).scalar_one()
    return value


def _state(migrator_engine: Engine, identifier: uuid.UUID) -> tuple[str | None, datetime | None]:
    with migrator_engine.connect() as connection:
        line = connection.execute(
            text("SELECT end_reason, ended_at FROM jini.sessions WHERE id = :id"),
            {"id": identifier},
        ).one_or_none()
    return (line.end_reason, line.ended_at) if line else ("supprimée", None)


def test_expired_sessions_are_marked_ended(
    settings: Settings,
    app_engine: Engine,
    migrator_engine: Engine,
    create_session: Callable[..., uuid.UUID],
) -> None:
    inactive = create_session(timedelta(hours=10), seen_ago=timedelta(hours=9))
    too_long = create_session(timedelta(hours=13), seen_ago=timedelta(minutes=5))
    active = create_session(timedelta(hours=1), seen_ago=timedelta(minutes=10))

    end_expired_sessions(app_engine, settings, NOW)

    # Terminée à l'instant où elle a réellement expiré, pas à l'instant de la tâche.
    assert _state(migrator_engine, inactive) == (
        "expired",
        NOW - timedelta(hours=9) + timedelta(hours=8),
    )
    assert _state(migrator_engine, too_long) == (
        "expired",
        NOW - timedelta(hours=13) + timedelta(hours=12),
    )
    assert _state(migrator_engine, active) == (None, None)
    # Une session terminée ne garde plus l'ID token ; une session en cours, si.
    assert _id_token(migrator_engine, inactive) is None
    assert _id_token(migrator_engine, active) == "id-token-de-test"


def test_abandoned_login_requests_lose_their_secrets(
    settings: Settings, app_engine: Engine, migrator_engine: Engine
) -> None:
    states = {f"etat-{uuid.uuid4().hex}": minutes for minutes in (30, 2)}
    with migrator_engine.begin() as connection:
        for state, minutes in states.items():
            connection.execute(
                text(
                    "INSERT INTO jini.login_requests (state, nonce, code_verifier, created_at, "
                    "expires_at) VALUES (:state, 'n', 'v', :creation_time, "
                    ":creation_time + interval '10 minutes')"
                ),
                {"state": state, "creation_time": NOW - timedelta(minutes=minutes)},
            )
    try:
        end_expired_sessions(app_engine, settings, NOW)

        with migrator_engine.connect() as connection:
            lines = connection.execute(
                text(
                    "SELECT state, nonce, code_verifier FROM jini.login_requests "
                    "WHERE state = ANY(:states)"
                ),
                {"states": list(states)},
            ).all()
        remaining_secrets = {states[line.state]: (line.nonce, line.code_verifier) for line in lines}
        # Expirée depuis 20 minutes : secrets effacés. Encore valable : intacte.
        assert remaining_secrets == {30: (None, None), 2: ("n", "v")}
    finally:
        with migrator_engine.begin() as connection:
            connection.execute(
                text("DELETE FROM jini.login_requests WHERE state = ANY(:states)"),
                {"states": list(states)},
            )


def test_purge_deletes_only_after_12_months(
    settings: Settings,
    purge_engine: Engine,
    migrator_engine: Engine,
    create_session: Callable[..., uuid.UUID],
) -> None:
    old = create_session(timedelta(days=400), ended_ago=timedelta(days=370))
    recent = create_session(timedelta(days=200), ended_ago=timedelta(days=200))
    expired_never_marked = create_session(timedelta(days=380))
    ongoing = create_session(timedelta(minutes=5))

    summary = purge(purge_engine, settings, NOW)

    assert _state(migrator_engine, old) == ("supprimée", None)
    assert _state(migrator_engine, expired_never_marked) == ("supprimée", None)
    assert _state(migrator_engine, recent)[0] == "logout"
    assert _state(migrator_engine, ongoing) == (None, None)
    assert summary["sessions"] >= 2


def test_purge_deletes_old_login_requests(
    settings: Settings, purge_engine: Engine, migrator_engine: Engine
) -> None:
    states = {f"etat-{uuid.uuid4().hex}": days for days in (400, 10)}
    with migrator_engine.begin() as connection:
        for state, days in states.items():
            connection.execute(
                text(
                    "INSERT INTO jini.login_requests (state, created_at, expires_at) "
                    "VALUES (:state, :creation_time, :creation_time + interval '10 minutes')"
                ),
                {"state": state, "creation_time": NOW - timedelta(days=days)},
            )
    try:
        purge(purge_engine, settings, NOW)

        with migrator_engine.connect() as connection:
            remaining_states = connection.execute(
                text("SELECT state FROM jini.login_requests WHERE state = ANY(:states)"),
                {"states": list(states)},
            ).scalars()
            assert [states[e] for e in remaining_states] == [10]
    finally:
        with migrator_engine.begin() as connection:
            connection.execute(
                text("DELETE FROM jini.login_requests WHERE state = ANY(:states)"),
                {"states": list(states)},
            )


def _audit_with_context(app_engine: Engine, occurred_at: datetime) -> uuid.UUID:
    with Session(app_engine) as db, db.begin():
        event = record_event(
            db,
            category=Category.SECURITY,
            action="test.context",
            actor_id=None,
            resource_type="test",
            resource_id=None,
            occurred_at=occurred_at,
            context=Context(ip_address="192.0.2.10", user_agent="navigateur de test"),
        )
        return event.id


def _has_context(migrator_engine: Engine, event_id: uuid.UUID) -> bool:
    with migrator_engine.connect() as connection:
        return bool(
            connection.execute(
                text("SELECT count(*) FROM jini.audit_event_contexts WHERE event_id = :id"),
                {"id": event_id},
            ).scalar_one()
        )


def test_audit_ip_addresses_are_purged_after_12_months(
    settings: Settings, app_engine: Engine, purge_engine: Engine, migrator_engine: Engine
) -> None:
    """ADR-0010 : IP et appareil hors de la chaîne, purgés à 12 mois ; l'entrée reste."""
    old = _audit_with_context(app_engine, NOW - timedelta(days=370))
    recent = _audit_with_context(app_engine, NOW - timedelta(days=200))

    summary = purge(purge_engine, settings, NOW)

    assert not _has_context(migrator_engine, old)
    assert _has_context(migrator_engine, recent)
    assert summary["audit_contexts"] >= 1
    with migrator_engine.connect() as connection:
        assert verify_chain(connection, "audit").ok


def test_purge_role_cannot_touch_the_audit_chain(purge_engine: Engine) -> None:
    with purge_engine.connect() as connection, pytest.raises(Exception, match="permission"):
        connection.execute(text("DELETE FROM jini.audit_events"))


def test_retention_pass_leaves_a_verifiable_audit_entry(
    settings: Settings,
    app_engine: Engine,
    purge_engine: Engine,
    migrator_engine: Engine,
    create_session: Callable[..., uuid.UUID],
) -> None:
    create_session(timedelta(days=400), ended_ago=timedelta(days=370))
    summary = run_retention(app_engine, purge_engine, settings, NOW)

    with migrator_engine.connect() as connection:
        entry = connection.execute(
            text(
                "SELECT category, actor_id, resource_type, after FROM jini.audit_events "
                "WHERE action = 'retention.completed' ORDER BY sequence DESC LIMIT 1"
            )
        ).one()
        assert verify_chain(connection, "audit").ok
    assert entry.category == "security"
    assert entry.actor_id is None
    assert entry.resource_type == "retention"
    # Uniquement des nombres (D48).
    assert set(entry.after) == {
        "message_reports_erased",
        "message_read_times_erased",
        "push_subscriptions_deleted",
        "sessions_ended",
        "sessions_deleted",
        "login_requests_deleted",
        "audit_contexts_deleted",
        "file_links_deleted",
        "messages_erased",
        "message_versions_erased",
        "message_attachments_erased",
        "message_statuses_erased",
        "scheduled_messages_erased",
    }
    assert all(isinstance(value, int) for value in entry.after.values())
    assert entry.after["sessions_deleted"] == summary["sessions_deleted"] >= 1
