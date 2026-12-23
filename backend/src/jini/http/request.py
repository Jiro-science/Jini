"""Identifiant de requête et gestion globale des erreurs.

Chaque requête reçoit un identifiant aléatoire (jamais celui fourni par le client), renvoyé dans
l'en-tête X-Request-ID et repris dans les journaux. Une erreur inattendue renvoie un message
générique et cet identifiant ; le détail (trace, message interne) ne va que dans les journaux.
"""

import logging
import re
import time
import uuid
from contextvars import ContextVar

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from jini.capital.amounts import AmountTooSmallError
from jini.http.asgi import replace_headers, send_json

logger = logging.getLogger("jini.request")
access_logger = logging.getLogger("jini.access")

request_id_var: ContextVar[str | None] = ContextVar("request_id_var", default=None)

INTERNAL_ERROR_MESSAGE = "Erreur interne. Réessayez plus tard."


class RequestHandling:
    """Middleware ASGI : identifiant de requête, erreurs inattendues converties en 500 générique."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        identifier = uuid.uuid4().hex
        token = request_id_var.set(identifier)
        start = time.perf_counter()
        response_started = False
        status = 500

        async def send_tracked(message: Message) -> None:
            nonlocal response_started, status
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                replace_headers(message, {"x-request-id": identifier})
            await send(message)

        try:
            await self.app(scope, receive, send_tracked)
        except Exception:
            logger.exception("Erreur inattendue", extra={"request_id": identifier})
            if response_started:
                raise
            await send_json(
                send_tracked, 500, {"detail": INTERNAL_ERROR_MESSAGE, "request_id": identifier}
            )
        finally:
            # Chemin sans paramètres d'URL (ils peuvent contenir des jetons) ; ni IP ni corps.
            access_logger.info(
                "requête",
                extra={
                    "request_id": identifier,
                    "method": scope["method"],
                    "path": loggable_path(scope["path"]),
                    "status": status,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                },
            )
            request_id_var.reset(token)


# Segments de chemin qui portent un jeton ou un code (audit M1) : masqués dans le journal.
_SECRET_SEGMENTS = re.compile(r"(/api/(?:sign|signup|verify)/|/download/)[^/]+")


def loggable_path(path: str) -> str:
    """Le chemin sans les jetons : `/api/sign/<jeton>/code` devient `/api/sign/***/code`."""
    return _SECRET_SEGMENTS.sub(r"\1***", path)


async def validation_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    """422 sans recopier la saisie : la valeur envoyée peut être sensible (montant, nom…)."""
    if not isinstance(exc, RequestValidationError):
        raise exc
    fields = [
        {
            "field": ".".join(str(part) for part in detail.get("loc", ())),
            "message": "Valeur invalide pour ce champ.",
        }
        for detail in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": fields})


async def amount_too_small_handler(_request: Request, exc: Exception) -> JSONResponse:
    """422 pour un montant qui vaut zéro franc une fois arrondi, quelle que soit la page."""
    if not isinstance(exc, AmountTooSmallError):
        raise exc
    detail = {"code": "amount_invalid", "message": "Le montant vaut moins d'un franc."}
    return JSONResponse(status_code=422, content={"detail": detail})
