"""En-têtes de sécurité posés sur toutes les réponses de l'API.

L'API ne sert que du JSON : la politique de contenu interdit tout (aucun script, aucun cadre).
Caddy pose ses propres en-têtes pour l'interface web ; ceux-ci protègent l'API même appelée
sans le proxy (défense en profondeur).
"""

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from jini.http.asgi import remplacer_entetes

ENTETES_API: dict[str, str] = {
    "strict-transport-security": "max-age=63072000; includeSubDomains",
    "content-security-policy": "default-src 'none'; frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    # Les réponses de l'API peuvent contenir des données confidentielles : jamais en cache.
    "cache-control": "no-store",
}


class EntetesSecurite:
    """Middleware ASGI : ajoute (ou remplace) les en-têtes de sécurité de chaque réponse."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def envoyer(message: Message) -> None:
            if message["type"] == "http.response.start":
                remplacer_entetes(message, ENTETES_API)
            await send(message)

        await self.app(scope, receive, envoyer)
