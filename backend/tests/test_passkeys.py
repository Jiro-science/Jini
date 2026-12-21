"""Seconde passkey (D19, ADR-0023) : tableau de cas de la règle, client Zitadel simulé."""

import json
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest

from jini.config import Settings
from jini.identity.permissions import (
    BASE_PERMISSIONS,
    Roles,
    effective_permissions,
    permissions_for,
    second_passkey_missing,
)
from jini.identity.roles import Capacity, Function
from jini.identity.zitadel_accounts import ZitadelAccounts
from jini.identity.zitadel_config import ZitadelConfigError

PASSKEY = ("user", "mfa")
PRESIDENT = Roles(functions=frozenset({Function.PRESIDENT}), capacities=frozenset())
FOUNDER = Roles(functions=frozenset(), capacities=frozenset({Capacity.FOUNDER}))
FINANCE = Roles(functions=frozenset({Function.FINANCE}), capacities=frozenset())
ADMIN = Roles(functions=frozenset({Function.TECH_ADMIN}), capacities=frozenset())
EMPLOYEE = Roles(functions=frozenset({Function.EMPLOYEE}), capacities=frozenset())
SHAREHOLDER = Roles(functions=frozenset(), capacities=frozenset({Capacity.EXTERNAL_SHAREHOLDER}))
NOBODY = Roles(functions=frozenset(), capacities=frozenset())


@pytest.mark.parametrize(
    ("roles", "count", "missing"),
    [
        (PRESIDENT, None, True),
        (PRESIDENT, 0, True),
        # Une passkey suffit (porteur, 21/12/2026, ADR-0050).
        (PRESIDENT, 1, False),
        (PRESIDENT, 2, False),
        (FOUNDER, 0, True),
        (FOUNDER, 1, False),
        (FINANCE, 0, True),
        (FINANCE, 1, False),
        (ADMIN, 0, True),
        (ADMIN, 1, False),
        (EMPLOYEE, None, False),
        (EMPLOYEE, 0, False),
        (SHAREHOLDER, 1, False),
        (NOBODY, None, False),
    ],
)
def test_second_passkey_rule(roles: Roles, count: int | None, missing: bool) -> None:
    assert second_passkey_missing(roles, count) is missing
    expected = BASE_PERMISSIONS if missing else permissions_for(roles)
    assert effective_permissions(roles, PASSKEY, count) == expected


class FakeZitadel:
    def __init__(self, passkeys: int, login_name: Any = "awa@example.org") -> None:
        self.passkeys = passkeys
        self.name = login_name
        self.paths: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.paths.append(f"{request.method} {request.url.path}")
        if request.url.path == "/v2/users/42/passkeys/_search":
            assert json.loads(request.content) == {}
            return httpx.Response(200, json={"result": [{"id": i} for i in range(self.passkeys)]})
        if request.url.path == "/v2/users/42":
            return httpx.Response(200, json={"user": {"preferredLoginName": self.name}})
        return httpx.Response(404, json={"details": [{"id": "NOT-FOUND"}]})


def _accounts(fake: FakeZitadel, tmp_path: Path) -> ZitadelAccounts:
    token = tmp_path / "token"
    token.write_text("jeton-de-test", encoding="utf-8")
    settings = Settings(zitadel_service_token_file=token, oidc_issuer="http://auth.localhost")
    return ZitadelAccounts(settings, transport=httpx.MockTransport(fake.handle))


@pytest.mark.parametrize("count", [0, 1, 2])
def test_counts_passkeys(tmp_path: Path, count: int) -> None:
    fake = FakeZitadel(count)
    assert _accounts(fake, tmp_path).passkey_count("42") == count
    assert fake.paths == ["POST /v2/users/42/passkeys/_search"]


def test_reads_login_name(tmp_path: Path) -> None:
    assert _accounts(FakeZitadel(0), tmp_path).login_name("42") == "awa@example.org"


@pytest.mark.parametrize("name", [None, "", 12])
def test_missing_login_name_is_an_error(tmp_path: Path, name: Any) -> None:
    with pytest.raises(ZitadelConfigError):
        _accounts(FakeZitadel(0, name), tmp_path).login_name("42")


def test_zitadel_refusal_keeps_no_response_body(tmp_path: Path) -> None:
    with pytest.raises(ZitadelConfigError) as caught:
        _accounts(FakeZitadel(0), tmp_path).passkey_count("autre")
    assert caught.value.identifier == "NOT-FOUND"
