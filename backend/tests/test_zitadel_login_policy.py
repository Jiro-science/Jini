"""Politique de connexion de Zitadel : après l'ajout d'une passkey depuis « Mon compte »,
« Continuer » ramène dans Jini (retour du porteur, 21/12/2026), jamais ailleurs."""

import json
from pathlib import Path
from typing import Any

import httpx2 as httpx

from jini.identity.zitadel_config import (
    LOCKOUT_POLICY,
    ConfigSettings,
    Zitadel,
    configure_policies,
    login_policy,
)


def _settings(tmp_path: Path, app_url: str) -> ConfigSettings:
    pat = tmp_path / "pat"
    pat.write_text("jeton-de-test", encoding="utf-8")
    return ConfigSettings(app_url=app_url, zitadel_pat_file=pat)


def test_the_default_redirect_is_the_account_page_of_jini(tmp_path: Path) -> None:
    policy = login_policy(_settings(tmp_path, "https://jini.example.ga/"))
    assert policy["defaultRedirectUri"] == "https://jini.example.ga/account?passkey=added"
    # Le reste de la politique ne change pas (second facteur obligatoire, pas d'inscription).
    assert policy["forceMfa"] is True and policy["allowRegister"] is False


def test_configure_policies_sends_the_default_redirect(tmp_path: Path) -> None:
    sent: list[tuple[str, str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        sent.append((request.method, request.url.path, body))
        if request.url.path == "/admin/v1/policies/login" and request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "policy": {
                        "secondFactors": ["SECOND_FACTOR_TYPE_OTP", "SECOND_FACTOR_TYPE_U2F"],
                        "multiFactors": ["MULTI_FACTOR_TYPE_U2F_WITH_VERIFICATION"],
                    }
                },
            )
        if request.url.path == "/admin/v1/languages/default":
            return httpx.Response(200, json={"language": "fr"})
        return httpx.Response(200, json={})

    settings = _settings(tmp_path, "http://127.0.0.1:8080")
    zitadel = Zitadel(settings, transport=httpx.MockTransport(handle))
    configure_policies(zitadel, settings)
    put = [
        body for method, path, body in sent if (method, path) == ("PUT", "/admin/v1/policies/login")
    ]
    assert put and put[0]["defaultRedirectUri"] == "http://127.0.0.1:8080/account?passkey=added"


def test_wrong_passwords_never_lock_an_account() -> None:
    """Audit M3 (porteur, 22/12/2026) : 5 mots de passe faux ne bloquent pas le compte (déni
    de service sur le Président) ; les codes de second facteur restent limités à 5."""
    assert LOCKOUT_POLICY == {"maxPasswordAttempts": 0, "maxOtpAttempts": 5}
