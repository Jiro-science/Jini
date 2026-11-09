"""Contrôle d'origine : une requête modifiante venant d'un autre site est refusée.

CORS est fermé (aucun en-tête Access-Control-* n'est jamais émis) : un navigateur ne laisse donc
pas un autre site lire les réponses de l'API. Ce contrôle empêche en plus un autre site de
déclencher une modification (POST, PUT, PATCH, DELETE) avec la session de l'utilisateur :
- en-tête Origin présent et différent de l'adresse de Jini → refus ;
- en-tête Sec-Fetch-Site « cross-site » (navigateurs récents, même sans Origin) → refus.
Une requête sans aucun des deux (outil en ligne de commande, client mobile) passe ici : le jeton
CSRF du ticket de connexion (#11) protège la session dans tous les cas (SPEC §10.5).
"""

from urllib.parse import urlsplit

from starlette.types import ASGIApp, Receive, Scope, Send

from jini.http.asgi import send_json

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
DEFAULT_PORTS = {"http": 80, "https": 443}


def canonical_origin(url: str) -> str:
    """Forme canonique « schéma://hôte[:port] » : minuscules, port par défaut omis."""
    parts = urlsplit(url.strip())
    schema = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    if port is None or port == DEFAULT_PORTS.get(schema):
        return f"{schema}://{host}"
    return f"{schema}://{host}:{port}"


class OriginCheck:
    """Middleware ASGI : refuse (403) une requête modifiante venue d'un autre site."""

    def __init__(self, app: ASGIApp, allowed_origin: str) -> None:
        self.app = app
        self.allowed_origin = canonical_origin(allowed_origin)

    def _is_foreign(self, scope: Scope) -> bool:
        headers = dict(scope.get("headers", []))
        origin = headers.get(b"origin")
        if origin is not None:
            try:
                return canonical_origin(origin.decode("latin-1")) != self.allowed_origin
            except ValueError:
                return True
        return headers.get(b"sec-fetch-site") == b"cross-site"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] not in SAFE_METHODS
            and self._is_foreign(scope)
        ):
            await send_json(send, 403, {"detail": "Origine non autorisée."})
            return
        await self.app(scope, receive, send)
