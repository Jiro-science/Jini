"""Point d'entrée de l'API : assemble les modules sous le préfixe /api."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from jini.config import Settings, get_settings
from jini.health.routes import router as health_router
from jini.http.entetes import EntetesSecurite
from jini.http.origine import ControleOrigine
from jini.http.requete import GestionRequete, erreur_de_validation
from jini.identity.oidc import FournisseurOidc
from jini.identity.routes import router as identity_router
from jini.journalisation import configurer_journalisation

API_PREFIX = "/api"


@asynccontextmanager
async def demarrage(_app: FastAPI) -> AsyncIterator[None]:
    # Uvicorn configure ses journaux avant de démarrer l'application : on les remplace ici.
    configurer_journalisation()
    yield


def _horloge() -> datetime:
    return datetime.now(UTC)


def create_app(
    settings: Settings | None = None, fournisseur_oidc: FournisseurOidc | None = None
) -> FastAPI:
    settings = settings or get_settings()
    docs = settings.api_docs_enabled
    app = FastAPI(
        title="Jini",
        docs_url=f"{API_PREFIX}/docs" if docs else None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if docs else None,
        lifespan=demarrage,
    )
    app.state.settings = settings
    app.state.horloge = _horloge
    app.state.fournisseur_oidc = fournisseur_oidc or FournisseurOidc(settings)
    app.include_router(health_router, prefix=API_PREFIX)
    app.include_router(identity_router, prefix=API_PREFIX)
    app.add_exception_handler(RequestValidationError, erreur_de_validation)
    # Le dernier middleware ajouté s'exécute en premier. De l'extérieur vers l'intérieur :
    # en-têtes de sécurité (sur toute réponse, erreurs comprises) → identifiant de requête et
    # erreurs inattendues → contrôle d'origine → routes.
    app.add_middleware(ControleOrigine, origine_autorisee=settings.app_url)
    app.add_middleware(GestionRequete)
    app.add_middleware(EntetesSecurite)
    return app


app = create_app()
