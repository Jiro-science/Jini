"""Comptes de test du local (porteur, 18/11/2026) : passkey non exigée, en local seulement."""

import pytest
from pydantic import ValidationError

from jini.config import Settings
from jini.identity.permissions import (
    Roles,
    passkey_missing,
    second_passkey_missing,
    waive_passkeys,
)
from jini.identity.roles import Function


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
