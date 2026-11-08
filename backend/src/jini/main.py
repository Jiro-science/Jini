"""Point d'entrée de l'API : assemble les modules sous le préfixe /api."""

from fastapi import FastAPI

from jini.config import Settings, get_settings
from jini.health.routes import router as health_router

API_PREFIX = "/api"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    docs = settings.api_docs_enabled
    app = FastAPI(
        title="Jini",
        docs_url=f"{API_PREFIX}/docs" if docs else None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if docs else None,
    )
    app.include_router(health_router, prefix=API_PREFIX)
    return app


app = create_app()
