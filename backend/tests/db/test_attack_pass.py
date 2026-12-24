"""Passe d'attaque du socle (#27, D50), en local : chaque point d'entrée de l'API est attaqué
automatiquement, et le reste à chaque exécution (une route ajoutée est couverte d'office).

- sans session : rien n'est servi ;
- sans jeton CSRF : aucune écriture ;
- administrateur technique : aucune permission métier (élévation de privilèges) ;
- identifiants devinés (IDOR/BOLA) : un employé n'obtient jamais la ressource d'un autre, ni une
  erreur interne.
Rapport : docs/security/2026-11-18-passe-attaque-socle.md. Jamais contre la production.
"""

import re
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from jini.http.route_check import DeclaredRoute, iter_api_routes
from jini.identity.permissions import BASE_PERMISSIONS, PUBLIC_PERMISSION, Permission
from jini.identity.roles import Function

from .capital_support import Team

WRITES = ("POST", "PUT", "PATCH", "DELETE")
PARAM = re.compile(r"\{[^}]+\}")


def _routes(application: Any) -> Iterator[tuple[str, str, DeclaredRoute]]:
    for declared in iter_api_routes(application):
        if declared.permission in (None, PUBLIC_PERMISSION):
            continue
        # Identifiant deviné : un UUID que personne ne possède.
        path = PARAM.sub(lambda _: str(uuid.uuid4()), declared.path)
        for method in sorted(declared.methods - {"HEAD", "OPTIONS"}):
            yield method, path, declared


def _call(client: TestClient, method: str, path: str, headers: dict[str, str]) -> int:
    if method == "GET":
        return client.get(path, headers=headers).status_code
    return client.request(method, path, json={}, headers=headers).status_code


def test_nothing_is_served_without_a_session(application: Any, client: TestClient) -> None:
    served = [
        (method, path, status)
        for method, path, _ in _routes(application)
        if (status := _call(client, method, path, {})) not in (401, 403)
    ]
    assert served == []


def test_no_write_without_the_csrf_token(application: Any, team: Team) -> None:
    client, _ = team.as_(team.president)
    accepted = [
        (method, path, status)
        for method, path, _ in _routes(application)
        if method in WRITES and (status := _call(client, method, path, {})) not in (401, 403)
    ]
    assert accepted == []


def test_the_tech_admin_gets_no_business_permission(
    application: Any, team: Team, create_user: Any, assign: Any
) -> None:
    admin = create_user()
    assign(admin, function=Function.TECH_ADMIN)
    client, csrf = team.as_(admin)
    # Ses propres conversations ne sont pas un accès métier ; test_messaging.py vérifie qu'il ne lit
    # celles de personne d'autre.
    own = {
        Permission.EMPLOYEES_REGISTER,
        Permission.MESSAGING_USE,
        # ADR-0062 ; test_tech_admin.py vérifie leurs limites.
        Permission.ACCOUNTS_SUPPORT,
        Permission.TEAMS_ADMINISTER,
        Permission.SETTINGS_TECHNICAL,
    }
    allowed = {str(p) for p in BASE_PERMISSIONS | own}
    escalations = [
        (method, path, status)
        for method, path, declared in _routes(application)
        if declared.permission not in allowed
        and (status := _call(client, method, path, csrf)) != 403
    ]
    assert escalations == []


@pytest.mark.parametrize("who", ["employee", "associate"])
def test_guessed_identifiers_reveal_nothing(application: Any, team: Team, who: str) -> None:
    client, csrf = team.as_(getattr(team, who))
    leaks = []
    for method, path, declared in _routes(application):
        if not PARAM.search(declared.path):
            continue
        status = _call(client, method, path, csrf)
        # Refusé, introuvable, invalide ou en conflit ; jamais servi ni erreur interne.
        if status not in (403, 404, 409, 422):
            leaks.append((method, declared.path, status))
    assert leaks == []
