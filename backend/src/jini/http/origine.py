"""Contrôle d'origine : une requête modifiante venant d'un autre site est refusée.

CORS est fermé (aucun en-tête Access-Control-* n'est jamais émis) : un navigateur ne laisse donc
pas un autre site lire les réponses de l'API. Ce contrôle empêche en plus un autre site de
déclencher une modification (POST, PUT, PATCH, DELETE) avec la session de l'utilisateur ; il
complète le jeton CSRF du ticket de connexion (SPEC §10.5).
"""

import json
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Receive, Scope, Send

METHODES_SURES = {"GET", "HEAD", "OPTIONS"}


def origine_de(url: str) -> str:
    parties = urlsplit(url)
    return f"{parties.scheme}://{parties.netloc}".lower()


class ControleOrigine:
    """Middleware ASGI : refuse (403) une requête modifiante dont l'en-tête Origin est étranger."""

    def __init__(self, app: ASGIApp, origine_autorisee: str) -> None:
        self.app = app
        self.origine_autorisee = origine_de(origine_autorisee)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in METHODES_SURES:
            entetes = dict(scope.get("headers", []))
            origine = entetes.get(b"origin")
            if origine is not None and origine.decode("latin-1").lower() != self.origine_autorisee:
                corps = json.dumps({"detail": "Origine non autorisée."}).encode()
                await send(
                    {
                        "type": "http.response.start",
                        "status": 403,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"content-length", str(len(corps)).encode()),
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": corps})
                return
        await self.app(scope, receive, send)
