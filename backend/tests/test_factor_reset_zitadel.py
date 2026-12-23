"""Réinitialisation des facteurs chez Zitadel (ADR-0052, #70) : sessions fermées, chaque type
de facteur retiré, vérification qu'il n'en reste aucun, code de récupération, mail typé."""

import json
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest

from jini.config import Settings
from jini.identity.zitadel_accounts import ZitadelAccounts
from jini.identity.zitadel_config import ZitadelConfigError
from jini.mail import FactorRecovery, IdentityUserId, MemorySender, RecoveryCode

USER = "/v2/users/42"


class FakeZitadel:
    def __init__(self, left: tuple[str, ...] = ("AUTHENTICATION_METHOD_TYPE_PASSWORD",)) -> None:
        self.left = left
        self.calls: list[str] = []
        self.passwords: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        call = f"{request.method} {request.url.path}"
        self.calls.append(call)
        answers: dict[str, Any] = {
            "POST /v2/sessions/search": {"sessions": [{"id": "s1"}, {"id": "s2"}]},
            f"POST {USER}/passkeys/_search": {"result": [{"id": "p1"}]},
            f"POST {USER}/authentication_factors/_search": {
                "result": [
                    {"u2f": {"id": "u1", "name": "Clé"}},
                    {"otp": {}},
                    {"otpSms": {}},
                    {"otpEmail": {}},
                    {"state": "AUTH_FACTOR_STATE_READY"},
                ]
            },
            f"GET {USER}/authentication_methods": {"authMethodTypes": list(self.left)},
            f"POST {USER}/password_reset": {"verificationCode": "K7Q2ZP"},
        }
        if call == "POST /v2/sessions/search":
            assert json.loads(request.content) == {"queries": [{"userIdQuery": {"id": "42"}}]}
        if call == f"POST {USER}/password":
            body = json.loads(request.content)["newPassword"]
            assert body["changeRequired"] is False
            self.passwords.append(body["password"])
        if call == f"POST {USER}/password_reset":
            assert json.loads(request.content) == {"returnCode": {}}
        return httpx.Response(200, json=answers.get(call, {}))


def _accounts(fake: FakeZitadel, tmp_path: Path) -> ZitadelAccounts:
    token = tmp_path / "token"
    token.write_text("jeton-de-test", encoding="utf-8")
    settings = Settings(zitadel_service_token_file=token, oidc_issuer="http://auth.localhost")
    return ZitadelAccounts(settings, transport=httpx.MockTransport(fake.handle))


def test_ends_every_zitadel_session(tmp_path: Path) -> None:
    fake = FakeZitadel()
    assert _accounts(fake, tmp_path).end_sessions("42") == 2
    assert fake.calls[1:] == ["DELETE /v2/sessions/s1", "DELETE /v2/sessions/s2"]


def test_removes_each_kind_of_factor_and_keeps_the_password(tmp_path: Path) -> None:
    fake = FakeZitadel()
    assert _accounts(fake, tmp_path).remove_factors("42") == 5
    deleted = [c for c in fake.calls if c.startswith("DELETE")]
    assert deleted == [
        f"DELETE {USER}/passkeys/p1",
        f"DELETE {USER}/u2f/u1",
        f"DELETE {USER}/totp",
        f"DELETE {USER}/otp_sms",
        f"DELETE {USER}/otp_email",
    ]
    assert not any("password" in c and c.startswith("DELETE") for c in fake.calls)


@pytest.mark.parametrize(
    "left",
    [
        "AUTHENTICATION_METHOD_TYPE_PASSKEY",
        "AUTHENTICATION_METHOD_TYPE_U2F",
        "AUTHENTICATION_METHOD_TYPE_TOTP",
        "AUTHENTICATION_METHOD_TYPE_OTP_SMS",
        "AUTHENTICATION_METHOD_TYPE_OTP_EMAIL",
    ],
)
def test_a_factor_left_is_an_error_never_a_success(tmp_path: Path, left: str) -> None:
    fake = FakeZitadel(left=("AUTHENTICATION_METHOD_TYPE_PASSWORD", left))
    with pytest.raises(ZitadelConfigError, match="FACTORS_LEFT"):
        _accounts(fake, tmp_path).remove_factors("42")


def test_the_old_password_is_replaced_by_a_secret_never_kept(tmp_path: Path) -> None:
    """Audit E3 : après le déblocage, l'ancien mot de passe ne sert plus ; le nouveau, aléatoire,
    n'est ni rendu ni gardé (chaque appel en tire un autre)."""
    fake = FakeZitadel()
    accounts = _accounts(fake, tmp_path)
    assert accounts.lock_password("42") is None
    accounts.lock_password("42")
    assert fake.calls == [f"POST {USER}/password", f"POST {USER}/password"]
    first, second = fake.passwords
    assert first != second and len(first) >= 60


def test_recovery_code(tmp_path: Path) -> None:
    assert _accounts(FakeZitadel(), tmp_path).recovery_code("42") == RecoveryCode("K7Q2ZP")


def test_recovery_mail_links_to_the_password_page() -> None:
    settings = Settings(app_url="https://app.example.com", oidc_issuer="https://auth.example.com/")
    sender = MemorySender(settings)
    sender.send(
        ("awa@example.org",),
        FactorRecovery(IdentityUserId("399738481653317636"), RecoveryCode("K7Q2ZP")),
    )
    message = sender.sent[0]
    assert message.subject == "Jini : vos moyens de connexion ont été réinitialisés"
    link = "https://auth.example.com/ui/v2/login/password/set?userId=399738481653317636&code=K7Q2ZP"
    assert link in message.text
    assert "passkey" in message.text and "prévenez aussitôt le Président" in message.text


@pytest.mark.parametrize("code", ["", "abc123", "K7Q2ZP\nBcc: x", "K7Q-2ZP", "A" * 13])
def test_recovery_code_refuses_malformed_values(code: str) -> None:
    with pytest.raises(ValueError):
        RecoveryCode(code)


def test_recovery_mail_refuses_untyped_variables() -> None:
    with pytest.raises(ValueError):
        FactorRecovery("399738481653317636", RecoveryCode("K7Q2ZP"))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        FactorRecovery(IdentityUserId("399738481653317636"), "K7Q2ZP")  # type: ignore[arg-type]
