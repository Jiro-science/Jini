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

from jini.http.asgi import envoyer_json

METHODES_SURES = {"GET", "HEAD", "OPTIONS"}
PORTS_PAR_DEFAUT = {"http": 80, "https": 443}


def origine_de(url: str) -> str:
    """Forme canonique « schéma://hôte[:port] » : minuscules, port par défaut omis."""
    parties = urlsplit(url.strip())
    schema = parties.scheme.lower()
    hote = (parties.hostname or "").lower()
    port = parties.port
    if port is None or port == PORTS_PAR_DEFAUT.get(schema):
        return f"{schema}://{hote}"
    return f"{schema}://{hote}:{port}"


class ControleOrigine:
    """Middleware ASGI : refuse (403) une requête modifiante venue d'un autre site."""

    def __init__(self, app: ASGIApp, origine_autorisee: str) -> None:
        self.app = app
        self.origine_autorisee = origine_de(origine_autorisee)

    def _etrangere(self, scope: Scope) -> bool:
        entetes = dict(scope.get("headers", []))
        origine = entetes.get(b"origin")
        if origine is not None:
            try:
                return origine_de(origine.decode("latin-1")) != self.origine_autorisee
            except ValueError:
                return True
        return entetes.get(b"sec-fetch-site") == b"cross-site"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] not in METHODES_SURES
            and self._etrangere(scope)
        ):
            await envoyer_json(send, 403, {"detail": "Origine non autorisée."})
            return
        await self.app(scope, receive, send)
