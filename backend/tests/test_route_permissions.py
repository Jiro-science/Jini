"""Refus par défaut (RG-21, ticket #12) : chaque route déclare sa permission et son schéma de
réponse ; sinon l'application refuse de démarrer."""

from typing import Annotated, Any

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from jini.config import Settings
from jini.http.route_check import RouteDeclarationError, check_routes, iter_api_routes
from jini.identity.permissions import PUBLIC, Permission, requires
from jini.main import create_app


class Item(BaseModel):
    ok: bool


def test_every_route_declares_a_permission_and_a_response_model() -> None:
    app = create_app(Settings())
    routes = list(iter_api_routes(app))

    assert len(routes) >= 6, "les routes de l'application doivent être trouvées"
    undeclared = [r.path for r in routes if r.permission is None]
    assert undeclared == []
    check_routes(app)


def test_known_routes_declare_the_expected_permission() -> None:
    declared = {
        (r.path, tuple(sorted(r.methods))): r.permission
        for r in iter_api_routes(create_app(Settings()))
    }

    assert declared[("/api/health", ("GET",))] == "public"
    assert declared[("/api/auth/login", ("GET",))] == "public"
    assert declared[("/api/auth/callback", ("GET",))] == "public"
    assert declared[("/api/me", ("GET",))] == Permission.OWN_ACCOUNT_READ
    assert declared[("/api/auth/session", ("GET",))] == Permission.OWN_SESSION_MANAGE
    assert declared[("/api/auth/logout", ("POST",))] == Permission.OWN_SESSION_MANAGE


def test_route_without_permission_blocks_startup() -> None:
    app = create_app(Settings())

    @app.get("/api/test/undeclared", response_model=Item)
    def undeclared() -> Item:
        return Item(ok=True)

    with pytest.raises(RouteDeclarationError):
        check_routes(app)
    # Au démarrage réel (lifespan), l'application refuse aussi de servir.
    with pytest.raises(RouteDeclarationError), TestClient(app):
        pass


def test_route_without_response_model_blocks_startup() -> None:
    app = create_app(Settings())

    @app.get("/api/test/raw", dependencies=[PUBLIC])
    def raw() -> dict[str, bool]:
        return {"ok": True}

    with pytest.raises(RouteDeclarationError):
        check_routes(app)


def test_response_model_must_be_an_explicit_schema() -> None:
    app = create_app(Settings())

    @app.get("/api/test/untyped", dependencies=[PUBLIC], response_model=dict)
    def untyped() -> dict[str, bool]:
        return {"ok": True}

    with pytest.raises(RouteDeclarationError):
        check_routes(app)


def test_declared_route_with_schema_is_accepted() -> None:
    app = create_app(Settings())

    @app.get("/api/test/declared", response_model=Item)
    def declared(_session: Annotated[Any, requires(Permission.OWN_ACCOUNT_READ)]) -> Item:
        return Item(ok=True)

    check_routes(app)
