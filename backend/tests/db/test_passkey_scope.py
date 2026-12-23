"""Audit du 22/12/2026, E1 : un rôle sensible connecté sans passkey (mot de passe et TOTP) n'a
que le périmètre d'un employé, y compris derrière les permissions de base (coffre-fort,
objectifs, patrimoine). Noms inventés."""

import ast
from pathlib import Path
from typing import Any

import file_samples as samples
from fastapi.testclient import TestClient

from .capital_support import Team
from .login_support import _sign_in
from .test_files import _upload
from .test_files import store as store

TOTP = ["pwd", "otp", "mfa"]


def _without_passkey(team: Team, sub: str) -> tuple[TestClient, dict[str, str]]:
    client = TestClient(team.application, base_url="https://jini.test", follow_redirects=False)
    claims = {"amr": TOTP, "auth_time": int(team.clock.now.timestamp())}
    assert _sign_in(client, team.idp, sub, claims=claims).status_code == 302
    csrf = client.get("/api/auth/session").json()["csrf_token"]
    return client, {"X-CSRF-Token": csrf}


def test_a_sensitive_role_without_passkey_sees_the_vault_as_an_employee(
    team: Team, store: Any
) -> None:
    finance, csrf = team.as_(team.finance)
    file_id = _upload(finance, csrf["X-CSRF-Token"], "bail.pdf", samples.PDF).json()["id"]
    body = {
        "title": "Contrat de bail",
        "category": "contract",
        "roles": ["president", "finance"],
        "file_id": file_id,
    }
    assert finance.post("/api/vault", json=body, headers=csrf).status_code == 201

    # Avec sa passkey, le fondateur voit tout le coffre.
    founder, _ = team.as_(team.founder)
    titles = {d["title"] for d in founder.get("/api/vault").json()["documents"]}
    assert "Contrat de bail" in titles
    # Sans passkey : rien de réservé.
    founder, _ = _without_passkey(team, team.founder)
    titles = {d["title"] for d in founder.get("/api/vault").json()["documents"]}
    assert "Contrat de bail" not in titles
    # Le Président sans passkey n'ajoute rien au coffre.
    president, president_csrf = _without_passkey(team, team.president)
    upload = _upload(president, president_csrf["X-CSRF-Token"], "x.pdf", samples.PDF)
    body = {**body, "title": "Ajout sans passkey", "file_id": upload.json()["id"]}
    assert president.post("/api/vault", json=body, headers=president_csrf).status_code == 403


def test_base_modules_compute_scope_from_session_roles() -> None:
    """Le périmètre de la personne connectée (`_viewer`, `_actor`) se calcule avec
    `session_roles`, jamais avec les rôles bruts (`roles_of`)."""
    root = Path(__file__).resolve().parents[2] / "src" / "jini"
    for module, helper in (
        ("vault/routes.py", "_viewer"),
        ("objectives/routes.py", "_viewer"),
        ("assets/routes.py", "_actor"),
    ):
        tree = ast.parse((root / module).read_text(encoding="utf-8"))
        [function] = [
            node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == helper
        ]
        called = {
            node.func.id
            for node in ast.walk(function)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        assert "session_roles" in called and "roles_of" not in called, module
