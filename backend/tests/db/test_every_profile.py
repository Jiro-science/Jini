"""Tous les profils (demandé par le porteur le 24/12/2026) : chacun appelle chaque route. Jamais
d'erreur interne, et l'accès suit exactement les permissions annoncées à l'écran."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from jini.http.route_check import DeclaredRoute
from jini.identity.roles import Capacity, Function

from .test_attack_pass import PARAM
from .test_expenses import Office, office  # noqa: F401 (décor partagé)
from .test_extreme_inputs import _routes, departments_kept, ids  # noqa: F401 (décor partagé)
from .test_simultaneous_calls import _bodies

PROFILES: dict[str, tuple[Function | Capacity, ...]] = {
    "sans rôle": (),
    "employé": (Function.EMPLOYEE,),
    "associé extérieur": (Capacity.EXTERNAL_SHAREHOLDER,),
    "associé extérieur et employé": (Capacity.EXTERNAL_SHAREHOLDER, Function.EMPLOYEE),
    "responsable de pôle": (Function.DEPARTMENT_HEAD,),
    "RH": (Function.HR,),
    "admin technique": (Function.TECH_ADMIN,),
    "DG": (Function.GENERAL_MANAGER,),
    "fondateur": (Capacity.FOUNDER,),
    "fondateur et DG": (Capacity.FOUNDER, Function.GENERAL_MANAGER),
    "finance": (Function.FINANCE,),
    "Président": (Function.PRESIDENT,),
}


@pytest.mark.parametrize("profile", PROFILES)
def test_every_route_answers_every_profile(
    departments_kept: None,  # noqa: F811
    application: Any,
    office: Office,  # noqa: F811
    ids: dict[str, str],  # noqa: F811
    create_user: Any,
    assign: Any,
    profile: str,
) -> None:
    sub = create_user()
    for role in PROFILES[profile]:
        if isinstance(role, Function):
            assign(sub, function=role)
        else:
            assign(sub, capacity=role)
    client, csrf = office.team.as_(sub)
    permissions = set(client.get("/api/me").json()["permissions"])
    broken: list[str] = []
    wrong: list[str] = []

    def path_of(declared: DeclaredRoute) -> str:
        return PARAM.sub(lambda m: ids.get(m[0].strip("{}"), str(uuid.uuid4())), declared.path)

    def read(declared: DeclaredRoute) -> tuple[DeclaredRoute, int]:
        return declared, client.get(path_of(declared)).status_code

    routes = list(_routes(application))
    with ThreadPoolExecutor(6) as pool:
        for declared, status in pool.map(read, [r for r in routes if "GET" in r.methods]):
            allowed = declared.permission in permissions
            if status == 500:
                broken.append(f"GET {declared.path} {status}")
            if not allowed and status != 403:
                wrong.append(f"GET {declared.path} {status}, permission absente")
            if allowed and status == 403 and "{" not in declared.path:
                wrong.append(f"GET {declared.path} refusé malgré la permission")
    for declared in routes:
        for method in sorted(declared.methods - {"GET", "HEAD", "OPTIONS"}):
            status = client.request(
                method, path_of(declared), json=_bodies(declared, ids)[0], headers=csrf
            ).status_code
            if status == 500:
                broken.append(f"{method} {declared.path} {status}")
            if declared.permission not in permissions and status != 403:
                wrong.append(f"{method} {declared.path} {status}, permission absente")
    assert broken == []
    assert wrong == []
