"""Valeurs extrêmes (essais sur la démo, 24/12/2026) : chaque route reçoit un corps bien formé, puis
une valeur extrême par champ. Un refus est normal, une erreur interne jamais.

Les corps viennent des schémas déclarés : une route ajoutée est couverte d'office.
"""

import re
import uuid
from collections import Counter
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.files.storage import MemoryFileStore
from jini.http.route_check import DeclaredRoute, iter_api_routes
from jini.identity.permissions import PUBLIC_PERMISSION

from .capital_support import MESSAGING_TABLES, Team, _register
from .test_attack_pass import PARAM
from .test_capital_import import _upload
from .test_expenses import Office, office  # noqa: F401 (décor partagé)
from .test_signatures import CONTRACT

# Déconnexion, ou flux sans fin : hors sujet ici.
SKIPPED = {"/api/auth/logout", "/api/messaging/stream"}
DECISION = {"decided_on": "2026-11-02", "title": "Essai", "summary": "Essai extrême"}
# Ce que les décors partagés n'effacent pas avant les pôles et les personnes.
CREATED = (
    "payslips",
    "payroll_item_cancellations",
    "payroll_items",
    "employment_contracts",
    "budget_alerts",
    "department_budgets",
    "revenues",
    "partner_departments",
)
# Ce qui clôt une ressource passe à la fin : les autres routes en ont besoin.
LAST = re.compile(r"/(closed|close|cancel|delete|decline|reject|remove|departure|sign)$")
PEOPLE = ("user", "person", "owner", "referent", "assignee", "concerns_user", "people", "member")


def _plausible(name: str, schema: dict[str, Any], defs: dict[str, Any], ids: dict[str, str]) -> Any:
    if "$ref" in schema:
        return _plausible(name, defs[schema["$ref"].rsplit("/", 1)[1]], defs, ids)
    if "anyOf" in schema:
        return _plausible(name, schema["anyOf"][0], defs, ids)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    kind, form = schema.get("type"), schema.get("format")
    if kind == "object" or "properties" in schema:
        return _body(schema, defs, ids)
    if kind == "array":
        return [_plausible(name, schema.get("items", {}), defs, ids)]
    if form == "uuid":
        return next((ids[k] for k in ids if k in name), str(uuid.uuid4()))
    if form == "date":
        return "2026-11-01"
    if form == "date-time":
        return "2026-12-20T10:00:00Z"
    if kind in ("number", "integer"):
        return max(1, schema.get("minimum", 1))
    if kind == "boolean":
        return True
    if "period" in name or "month" in name:
        return "2026-11"
    return "10000" if "pattern" in schema else "Essai extrême"[: schema.get("maxLength", 99)]


def _body(schema: dict[str, Any], defs: dict[str, Any], ids: dict[str, str]) -> dict[str, Any]:
    return {k: _plausible(k, v, defs, ids) for k, v in schema.get("properties", {}).items()}


def _extremes(value: Any, schema: dict[str, Any]) -> list[Any]:
    """Valeurs extrêmes du même genre que la valeur plausible."""
    if isinstance(value, bool):
        return []
    if isinstance(value, dict):
        return [{}]
    if isinstance(value, list):
        inner = _extremes(value[0], {}) if value else []
        return [[], value * 2, *([item] for item in inner)]
    if value == "2026-11-01":
        return ["0001-01-01", "2000-01-01", "9999-12-31"]
    if value == "2026-12-20T10:00:00Z":
        return ["0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-12:00", "2026-12-20T10:00:00"]
    if isinstance(value, int) or value == "10000":
        return [0, -1, 2**31, 2**63, "0.01", "9999999999999999.99", "1E+17", "NaN", "Infinity"]
    return ["a\x00b", "\x00", "\u202e\U0001f600é", "%_\\'\"", "0000-01", "9999-12", "a" * 60_000]


def _routes(application: Any) -> Iterator[DeclaredRoute]:
    for declared in iter_api_routes(application):
        if declared.permission not in (None, PUBLIC_PERMISSION) and declared.path not in SKIPPED:
            yield declared


@pytest.fixture
def departments_kept(migrator_engine: Engine, migrated_db: None) -> Iterator[None]:
    """Demandé en premier, donc nettoyé en dernier : les pôles créés par les essais."""
    with migrator_engine.connect() as c:
        before = list(c.execute(text("SELECT id FROM jini.departments")).scalars())
    yield
    with migrator_engine.begin() as c:
        c.execute(
            text("DELETE FROM jini.departments WHERE NOT (id = ANY(:kept))"), {"kept": before}
        )


@pytest.fixture
def ids(
    application: Any,
    office: Office,  # noqa: F811
    app_engine: Engine,
    migrator_engine: Engine,
) -> Iterator[dict[str, str]]:
    """De vraies ressources : sans elles, chaque route s'arrêterait à « introuvable »."""
    application.state.file_store = MemoryFileStore()
    team = office.team
    known = {
        "shareholder": _register(team, app_engine, team.founder, "founder"),
        "department": office.ops,
        "category": office.category,
        "file": _upload(team, team.finance, CONTRACT, "essai.pdf"),
        **{name: team.user_id(app_engine, team.employee) for name in PEOPLE},
    }

    def create(sub: str, key: str, path: str, **body: Any) -> None:
        client, csrf = team.as_(sub)
        response = client.post(f"/api{path}", json=body, headers=csrf)
        assert response.status_code == 201, response.text
        known[key] = response.json()["id"]

    why = {"rationale": "Essai extrême"}
    create(team.finance, "conversation_id", "/messaging/groups", people=[known["person"]])
    talk = f"/messaging/conversations/{known['conversation_id']}"
    create(team.finance, "message_id", f"{talk}/messages", body="Bonjour")
    create(team.finance, "channel", "/messaging/teams", name="Essai")
    with app_engine.connect() as c:
        known["team_id"] = str(c.execute(text("SELECT id FROM jini.message_teams")).scalar_one())
    loan = {"lender_kind": "third_party", "lender_name": "Banque", "amount": "100000"}
    create(team.finance, "loan_id", "/loans", granted_on="2026-11-01", **loan, **why)
    create(team.president, "decision", "/decisions", **DECISION)
    create(
        team.finance,
        "request_id",
        "/signatures",
        title="Contrat",
        file_id=known["file"],
        expires_at=(team.clock.now + timedelta(days=10)).isoformat(),
        signers=[{"user_id": known["user"]}],
    )
    known["file"] = _upload(team, team.finance, CONTRACT + b"\n", "essai-2.pdf")
    yield known
    with migrator_engine.begin() as c:
        for table in (*MESSAGING_TABLES, *CREATED):
            c.execute(text(f"DELETE FROM jini.{table}"))  # noqa: S608 (nom fixe)


def _order(declared: DeclaredRoute) -> tuple[bool, int, str]:
    path = declared.path
    return LAST.search(path) is not None, path.count("/"), path


def _client(team: Team, method: str, path: str) -> tuple[TestClient, dict[str, str]]:
    """La première personne qui a le droit d'appeler cette route."""
    for sub in (team.finance, team.president, team.founder, team.associate, team.employee):
        client, csrf = team.as_(sub)
        if client.request(method, path, json={}, headers=csrf).status_code != 403:
            return client, csrf
    return team.as_(team.president)


def test_no_extreme_value_breaks_the_server(
    departments_kept: None,
    application: Any,
    office: Office,  # noqa: F811
    ids: dict[str, str],
) -> None:
    team = office.team
    broken: list[tuple[str, str, str, str]] = []
    seen: Counter[int] = Counter()

    def path_of(declared: DeclaredRoute) -> str:
        return PARAM.sub(lambda m: ids.get(m[0].strip("{}"), str(uuid.uuid4())), declared.path)

    for declared in sorted(_routes(application), key=_order):
        field = declared.route.body_field
        for method in sorted(declared.methods - {"HEAD", "OPTIONS"}):
            path = path_of(declared)
            client, csrf = _client(team, method, path)
            for param in declared.route.dependant.query_params:
                for value in ("a\x00b", "-1", "9" * 30, "0000-01", "9999-12", "NaN", "é" * 500):
                    status = client.request(
                        method, path, params={param.alias: value}, headers=csrf
                    ).status_code
                    seen[status] += 1
                    if status == 500:
                        broken.append((method, declared.path, param.alias, repr(value)[:30]))
            model = getattr(field, "type_", None) or getattr(
                getattr(field, "field_info", None), "annotation", None
            )
            if method == "GET" or not hasattr(model, "model_json_schema"):
                continue
            schema = model.model_json_schema()
            defs = schema.get("$defs", {})
            base = _body(schema, defs, ids)
            first = client.request(method, path, json=base, headers=csrf)
            full = dict(base)
            if first.status_code >= 400:
                # Des champs facultatifs s'excluent parfois : le strict nécessaire passe mieux.
                needed = {k: base[k] for k in schema.get("required", ())}
                second = client.request(method, path, json=needed, headers=csrf)
                if second.status_code < 400 or first.status_code == 422:
                    first, base = second, needed
            seen[first.status_code] += 1
            if first.status_code == 500:
                broken.append((method, declared.path, "corps plausible", ""))
            if first.status_code == 201 and "id" in first.json():
                # La ressource créée sert aux routes suivantes (`/expenses/{expense_id}/…`).
                for later in _routes(application):
                    if later.path.startswith(declared.path + "/{"):
                        ids.setdefault(
                            later.path[len(declared.path) + 2 :].split("}")[0], first.json()["id"]
                        )
            for name, value in full.items():
                for extreme in _extremes(value, schema):
                    status = client.request(
                        method, path, json={**base, name: extreme}, headers=csrf
                    ).status_code
                    seen[status] += 1
                    if status == 500:
                        broken.append((method, declared.path, name, repr(extreme)[:30]))
    # Des appels ont bien abouti : l'essai ne s'arrête pas aux refus.
    assert seen[201] > 100
    assert broken == []
