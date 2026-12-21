"""Serveur de l'application React construite pour le déploiement Render."""

from pathlib import Path

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, Response


class Frontend:
    """Expose les fichiers statiques et laisse React gérer les routes côté navigateur."""

    def __init__(self, app, directory: str) -> None:
        self.app = app
        self.directory = Path(directory).resolve()
        self.index = self.directory / "index.html"

    async def __call__(self, scope, receive, send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] not in ("GET", "HEAD")
            or not self.index.is_file()
            or scope["path"] == "/api"
            or scope["path"].startswith("/api/")
        ):
            await self.app(scope, receive, send)
            return

        path = scope["path"].lstrip("/")
        candidate = (self.directory / path).resolve()
        if candidate != self.directory and self.directory not in candidate.parents:
            response = Response(status_code=404)
        elif candidate.is_file():
            response = FileResponse(candidate)
        elif not Path(path).suffix:
            response = FileResponse(self.index)
        else:
            response = Response(status_code=404)
        await response(scope, receive, send)
