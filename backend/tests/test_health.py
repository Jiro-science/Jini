"""Couture 1 (API HTTP) : la route de santé et la documentation désactivée par défaut."""

from fastapi.testclient import TestClient

from jini.config import Settings
from jini.main import create_app


def test_health_repond_ok() -> None:
    client = TestClient(create_app(Settings()))

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_documentation_api_desactivee_par_defaut() -> None:
    client = TestClient(create_app(Settings()))

    assert client.get("/api/docs").status_code == 404
    assert client.get("/api/openapi.json").status_code == 404


def test_documentation_api_activable_en_local() -> None:
    client = TestClient(create_app(Settings(api_docs_enabled=True)))

    assert client.get("/api/openapi.json").status_code == 200
