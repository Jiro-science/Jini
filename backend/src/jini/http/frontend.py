"""Serveur de l'application React construite, pour la démonstration Render.

Sur Render, aucun Caddy ne précède l'API : ce middleware sert les fichiers compilés de
l'interface et pose les mêmes en-têtes de sécurité que `proxy/Caddyfile` (aucun script ni style
en ligne, aucune ressource externe, pas de cadre). Les routes `/api` ne passent pas ici et
gardent les en-têtes plus stricts de `SecurityHeaders`. Sans dossier compilé (pile locale), le
middleware s'efface et l'API reste seule.
"""

from pathlib import Path

from starlette.responses import FileResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from jini.http.asgi import replace_headers

WEB_HEADERS: dict[str, str] = {
    "content-security-policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'"
    ),
    "strict-transport-security": "max-age=63072000; includeSubDomains",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    "cross-origin-embedder-policy": "require-corp",
}

# Fichiers à empreinte (Vite) : cache long ; la page elle-même : toujours revalidée.
ASSETS_CACHE = "public, max-age=31536000, immutable"
PAGE_CACHE = "no-cache"


def _is_api(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


class Frontend:
    """Expose les fichiers statiques et laisse React gérer les routes côté navigateur."""

    def __init__(self, app: ASGIApp, directory: str) -> None:
        self.app = app
        self.directory = Path(directory).resolve()
        self.index = self.directory / "index.html"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] not in ("GET", "HEAD")
            or _is_api(scope["path"])
            or not self.index.is_file()
        ):
            await self.app(scope, receive, send)
            return

        path = scope["path"].lstrip("/")
        candidate = (self.directory / path).resolve()
        if candidate != self.directory and self.directory not in candidate.parents:
            response: Response = Response(status_code=404)
        elif candidate.is_file():
            response = FileResponse(candidate)
        elif not Path(path).suffix:
            response = FileResponse(self.index)
        else:
            response = Response(status_code=404)

        headers = dict(WEB_HEADERS)
        headers["cache-control"] = ASSETS_CACHE if path.startswith("assets/") else PAGE_CACHE

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                replace_headers(message, headers)
            await send(message)

        await response(scope, receive, send_with_headers)
