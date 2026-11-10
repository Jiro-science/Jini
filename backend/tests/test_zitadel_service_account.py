"""Compte de service de l'API dans Zitadel (ADR-0020) : rôle ORG_USER_MANAGER seulement, jeton
écrit dans le volume privé, anciens jetons révoqués, rien régénéré quand le fichier existe."""

import json
from pathlib import Path
from typing import Any

import httpx2 as httpx

from jini.identity.zitadel_config import ConfigSettings, Zitadel, configure_service_account


class FakeZitadel:
    def __init__(self, *, existing_user: bool, existing_member: bool, old_tokens: int) -> None:
        self.user_exists = existing_user
        self.member_exists = existing_member
        self.tokens = [f"ancien-{i}" for i in range(old_tokens)]
        self.requests: list[tuple[str, str, Any]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        path = request.url.path
        self.requests.append((request.method, path, body))
        if path == "/v2/users":
            result = [{"userId": "sa-1"}] if self.user_exists else []
            return httpx.Response(200, json={"result": result})
        if path == "/management/v1/users/machine":
            self.user_exists = True
            return httpx.Response(200, json={"userId": "sa-1"})
        if path == "/management/v1/orgs/me/members/_search":
            return httpx.Response(200, json={"result": [{}] if self.member_exists else []})
        if path.startswith("/management/v1/orgs/me/members"):
            self.member_exists = True
            return httpx.Response(200, json={})
        if path == "/management/v1/users/sa-1/pats/_search":
            return httpx.Response(200, json={"result": [{"id": t} for t in self.tokens]})
        if path.startswith("/management/v1/users/sa-1/pats/") and request.method == "DELETE":
            self.tokens.remove(path.rsplit("/", 1)[1])
            return httpx.Response(200, json={})
        if path == "/management/v1/users/sa-1/pats":
            self.tokens.append("nouveau")
            return httpx.Response(200, json={"tokenId": "nouveau", "token": "jeton-de-test"})
        return httpx.Response(404, json={})


def _run(fake: FakeZitadel, tmp_path: Path) -> None:
    pat = tmp_path / "admin.pat"
    pat.write_text("jeton-admin-de-test", encoding="utf-8")
    settings = ConfigSettings(zitadel_pat_file=pat, service_token_dir=tmp_path)
    zitadel = Zitadel(settings, transport=httpx.MockTransport(fake.handle))
    try:
        configure_service_account(zitadel, settings)
    finally:
        zitadel.close()


def test_creates_the_service_account_with_user_manager_role_only(tmp_path: Path) -> None:
    fake = FakeZitadel(existing_user=False, existing_member=False, old_tokens=0)

    _run(fake, tmp_path)

    granted = [b for m, p, b in fake.requests if p == "/management/v1/orgs/me/members"]
    assert granted == [{"userId": "sa-1", "roles": ["ORG_USER_MANAGER"]}]
    # Aucun appel sur l'instance (IAM) ni sur les politiques.
    assert not [p for _, p, _ in fake.requests if p.startswith(("/admin/", "/system/"))]
    assert (tmp_path / "token").read_text(encoding="utf-8").strip() == "jeton-de-test"


def test_missing_token_file_revokes_old_tokens(tmp_path: Path) -> None:
    fake = FakeZitadel(existing_user=True, existing_member=True, old_tokens=2)

    _run(fake, tmp_path)

    assert fake.tokens == ["nouveau"]
    roles = [b for m, p, b in fake.requests if m == "PUT"]
    assert roles == [{"roles": ["ORG_USER_MANAGER"]}]


def test_existing_token_is_kept(tmp_path: Path) -> None:
    (tmp_path / "token").write_text("jeton-en-place\n", encoding="utf-8")
    fake = FakeZitadel(existing_user=True, existing_member=True, old_tokens=1)

    _run(fake, tmp_path)

    assert fake.tokens == ["ancien-0"]
    assert (tmp_path / "token").read_text(encoding="utf-8").strip() == "jeton-en-place"
