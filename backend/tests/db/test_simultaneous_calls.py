"""Appels simultanés (demandé par le porteur le 24/12/2026) : chaque route d'écriture reçoit cinq
fois le même appel au même instant, puis toutes les routes sont appelées pêle-mêle.

Une erreur interne trahit une contrainte ou un verrou mal géré ; deux succès, un doublon."""

import random
import re
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from jini.http.route_check import DeclaredRoute

from .test_attack_pass import PARAM
from .test_expenses import Office, office  # noqa: F401 (décor partagé)
from .test_extreme_inputs import (  # noqa: F401 (décor partagé)
    _body,
    _client,
    _order,
    _routes,
    departments_kept,
    ids,
)

AT_ONCE = 5
ONCE = re.compile(r"/(cancel|approve|validate|confirm|reject|decline|sign|departure|pay|verify)$")


def _bodies(declared: DeclaredRoute, ids: dict[str, str]) -> list[dict[str, Any]]:  # noqa: F811
    """Le strict nécessaire, puis tous les champs ; vide si la route n'attend rien."""
    field = declared.route.body_field
    model = getattr(field, "type_", None) or getattr(
        getattr(field, "field_info", None), "annotation", None
    )
    if model is None or not hasattr(model, "model_json_schema"):
        return [{}]
    schema = model.model_json_schema()
    full = _body(schema, schema.get("$defs", {}), ids)
    return [{k: full[k] for k in schema.get("required", ())}, full]


def test_simultaneous_calls_never_break_nor_double(
    departments_kept: None,  # noqa: F811
    application: Any,
    office: Office,  # noqa: F811
    ids: dict[str, str],  # noqa: F811
) -> None:
    team = office.team
    broken: list[tuple[str, str]] = []
    results: dict[str, Counter[int]] = {}

    def path_of(declared: DeclaredRoute) -> str:
        return PARAM.sub(lambda m: ids.get(m[0].strip("{}"), str(uuid.uuid4())), declared.path)

    with ThreadPoolExecutor(AT_ONCE) as pool:
        for declared in sorted(_routes(application), key=_order):
            for method in sorted(declared.methods - {"GET", "HEAD", "OPTIONS"}):
                path = path_of(declared)
                client, csrf = _client(team, method, path)
                for body in _bodies(declared, ids):
                    answers = list(
                        pool.map(
                            lambda _, b=body, c=client, h=csrf, m=method, p=path: c.request(
                                m, p, json=b, headers=h
                            ),
                            range(AT_ONCE),
                        )
                    )
                    counted = Counter(a.status_code for a in answers)
                    results[f"{method} {declared.path}"] = counted
                    if counted[500]:
                        broken.append((method, declared.path))
                    won = next((a for a in answers if a.status_code < 300), None)
                    if won is not None:
                        break
                if won is not None and won.status_code == 201 and "id" in won.json():
                    for later in _routes(application):
                        if later.path.startswith(declared.path + "/{"):
                            ids.setdefault(
                                later.path[len(declared.path) + 2 :].split("}")[0], won.json()["id"]
                            )
        # Ce qui clôt une ressource ne réussit qu'une fois.
        closing = {k: c for k, c in results.items() if ONCE.search(k)}
        assert closing
        assert [k for k, c in closing.items() if c[200] + c[201] > 1] == []

        # Pêle-mêle : deux routes qui verrouillent dans un ordre différent se bloqueraient.
        calls = []
        for declared in _routes(application):
            for method in sorted(declared.methods - {"HEAD", "OPTIONS"}):
                client, csrf = _client(team, method, path_of(declared))
                body = None if method == "GET" else _bodies(declared, ids)[0]
                calls += [(declared.path, client, csrf, method, path_of(declared), body)] * 3
        random.Random(24).shuffle(calls)  # noqa: S311 (ordre d'essai, sans secret)

        def call(item: Any) -> tuple[str, str, int]:
            route, client, csrf, method, path, body = item
            return method, route, client.request(method, path, json=body, headers=csrf).status_code

        broken += [(m, r) for m, r, status in pool.map(call, calls) if status == 500]
    assert sorted(set(broken)) == []
