"""Contrôle des routes au démarrage (RG-21, #12) : refus par défaut.

Chaque route de l'API doit :
- déclarer sa permission (`PUBLIC` ou `requires(...)`, jini.identity.permissions) ;
- déclarer un schéma de réponse explicite : un modèle Pydantic (`response_model`), jamais un
  objet ORM ni un dictionnaire libre ; seules les redirections (`RedirectResponse`) et les
  fichiers vérifiés (`VerifiedFileResponse`, #21) en sont dispensés.
Sinon l'application refuse de démarrer : une route oubliée n'est jamais servie.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.responses import RedirectResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel
from starlette.routing import BaseRoute

from jini.http.file_response import (
    EncryptedWorkbookResponse,
    EventStreamResponse,
    TemplateFileResponse,
    VerifiedFileResponse,
)
from jini.identity.permissions import PERMISSION_ATTRIBUTE


class RouteDeclarationError(RuntimeError):
    pass


def _permissions(dependant: Dependant) -> list[str]:
    found: list[str] = []
    for dependency in dependant.dependencies:
        declared = getattr(dependency.call, PERMISSION_ATTRIBUTE, None)
        if declared is not None:
            found.append(str(declared))
        found.extend(_permissions(dependency))
    return found


def _declared_in(dependencies: Iterable[Any]) -> list[str]:
    """Permissions déclarées au niveau d'une inclusion de routeur (`include_router(...)`)."""
    found = []
    for dependency in dependencies:
        declared = getattr(getattr(dependency, "dependency", None), PERMISSION_ATTRIBUTE, None)
        if declared is not None:
            found.append(str(declared))
    return found


@dataclass(frozen=True)
class DeclaredRoute:
    path: str
    methods: frozenset[str]
    route: APIRoute
    permissions: tuple[str, ...]

    @property
    def permission(self) -> str | None:
        """La permission déclarée ; None si aucune ou plusieurs (ambiguës)."""
        return self.permissions[0] if len(self.permissions) == 1 else None


def _documentation_paths(app: FastAPI) -> frozenset[str]:
    """Routes de la documentation interactive (désactivée par défaut, `api_docs_enabled`) :
    routes de Starlette en lecture seule, lues dans la configuration de l'application."""
    paths = (app.docs_url, app.redoc_url, app.openapi_url, app.swagger_ui_oauth2_redirect_url)
    return frozenset(p for p in paths if p)


def iter_api_routes(app: FastAPI) -> Iterator[DeclaredRoute]:
    """Toutes les routes de l'API, routeurs inclus compris (préfixe et dépendances
    d'inclusion). Depuis FastAPI 0.16x, un routeur inclus apparaît dans `app.routes` comme un
    seul objet qui garde le routeur d'origine : on le parcourt. Tout autre type de route est
    une erreur, jamais ignoré."""

    def walk(
        routes: Iterable[BaseRoute], prefix: str, inherited: tuple[str, ...]
    ) -> Iterator[DeclaredRoute]:
        for route in routes:
            if isinstance(route, APIRoute):
                yield DeclaredRoute(
                    path=prefix + route.path,
                    methods=frozenset(route.methods or ()),
                    route=route,
                    permissions=inherited + tuple(_permissions(route.dependant)),
                )
            elif hasattr(route, "original_router") and hasattr(route, "include_context"):
                context = route.include_context
                yield from walk(
                    route.original_router.routes,
                    prefix + (getattr(context, "prefix", "") or ""),
                    inherited + tuple(_declared_in(getattr(context, "dependencies", ()) or ())),
                )
            elif getattr(route, "path", None) in documentation:
                continue
            else:
                raise RouteDeclarationError(f"Type de route non contrôlable : {route!r}")

    documentation = _documentation_paths(app)
    yield from walk(app.routes, "", ())


def _explicit_schema(route: APIRoute) -> bool:
    if route.response_class in (
        RedirectResponse,
        VerifiedFileResponse,
        EncryptedWorkbookResponse,
        TemplateFileResponse,
        EventStreamResponse,
    ):
        return True
    model: Any = route.response_model
    return isinstance(model, type) and issubclass(model, BaseModel)


def check_routes(app: FastAPI) -> None:
    errors = []
    declared = list(iter_api_routes(app))
    if not declared:
        raise RouteDeclarationError("Aucune route trouvée : le contrôle ne vérifierait rien")
    for item in declared:
        label = f"{','.join(sorted(item.methods))} {item.path}"
        if item.permission is None:
            errors.append(f"{label} : permission absente ou multiple")
        if not _explicit_schema(item.route):
            errors.append(f"{label} : schéma de réponse explicite absent")
    if errors:
        raise RouteDeclarationError("Routes refusées : " + " ; ".join(errors))
