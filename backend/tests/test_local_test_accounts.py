"""Comptes de test du local (porteur, 18/11/2026) : passkey non exigée, en local seulement."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from jini.config import Settings
from jini.identity.permissions import (
    Roles,
    passkey_missing,
    recently_authenticated,
    second_passkey_missing,
    waive_passkeys,
)
from jini.identity.roles import Function
from jini.identity.sessions import CurrentSession


def _president() -> Roles:
    return Roles(functions=frozenset({Function.PRESIDENT}), capacities=frozenset())


def test_the_test_mode_is_refused_on_a_server() -> None:
    for environment in ("staging", "production"):
        with pytest.raises(ValidationError, match="JINI_LOCAL_TEST_ACCOUNTS"):
            Settings(environment=environment, local_test_accounts=True)


def test_passkeys_are_waived_only_in_local() -> None:
    try:
        waive_passkeys(Settings(environment="ci", local_test_accounts=True))
        assert passkey_missing(_president(), ("pwd", "otp"))
        waive_passkeys(Settings(environment="local", local_test_accounts=False))
        assert second_passkey_missing(_president(), 0)
        waive_passkeys(Settings(environment="local", local_test_accounts=True))
        assert not passkey_missing(_president(), ("pwd", "otp"))
        assert not second_passkey_missing(_president(), 0)
    finally:
        waive_passkeys(Settings(local_test_accounts=False))
    assert passkey_missing(_president(), ("pwd", "otp"))


@pytest.mark.parametrize(
    ("environment", "db_name", "demo_accounts", "waived"),
    [
        ("staging", "jini_render_demo", True, True),
        ("staging", "jini_render_demo", False, False),
        ("staging", "jini", True, False),
        ("production", "jini_demo", True, False),
    ],
)
def test_the_render_demo_waives_passkeys_only_on_a_demo_database(
    environment: str, db_name: str, demo_accounts: bool, waived: bool
) -> None:
    settings = Settings.model_construct(
        environment=environment,
        db_name=db_name,
        demo_accounts=demo_accounts,
        local_test_accounts=False,
    )
    assert settings.passkeys_waived() is waived


def test_the_demo_accepts_a_recent_password_sign_in_for_sensitive_actions() -> None:
    """Démo Render, téléphone sans passkey : mot de passe seul, toujours récent."""
    now = datetime.now(UTC)
    settings = Settings(local_test_accounts=False)

    def session(amr: tuple[str, ...], minutes: int) -> CurrentSession:
        return CurrentSession(
            id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            csrf_token=uuid.uuid4().hex,
            created_at=now,
            expires_at=now + timedelta(hours=1),
            previous_login_at=None,
            auth_time=now - timedelta(minutes=minutes),
            amr=amr,
            passkey_count=0,
        )

    demo = Settings.model_construct(
        environment="staging",
        db_name="jini_render_demo",
        demo_accounts=True,
        local_test_accounts=False,
    )
    try:
        assert not recently_authenticated(session(("pwd",), 1), now, settings)
        waive_passkeys(demo)
        assert recently_authenticated(session(("pwd",), 1), now, settings)
        assert not recently_authenticated(session(("pwd",), 60), now, settings)  # trop ancien
    finally:
        waive_passkeys(Settings(local_test_accounts=False))
    assert not recently_authenticated(session(("pwd",), 1), now, settings)
