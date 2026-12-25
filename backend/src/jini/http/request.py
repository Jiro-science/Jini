"""Identifiant de requête et gestion globale des erreurs.

Chaque requête reçoit un identifiant aléatoire (jamais celui fourni par le client), renvoyé dans
l'en-tête X-Request-ID et repris dans les journaux. Une erreur inattendue renvoie un message
générique et cet identifiant ; le détail (trace, message interne) ne va que dans les journaux.
"""

import json
import logging
import re
import time
import uuid
from contextvars import ContextVar

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from jini.capital.amounts import AmountTooSmallError, CentimesError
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
        except ClientDisconnect:
            # La personne a perdu le réseau ou fermé la page : personne à qui répondre, et rien
            # d'anormal côté serveur (499, convention de nginx).
            status = 499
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


def _has_nul(value: object) -> bool:
    if isinstance(value, str):
        return "\x00" in value
    if isinstance(value, dict):
        return any(_has_nul(key) or _has_nul(item) for key, item in value.items())
    return isinstance(value, list) and any(_has_nul(item) for item in value)


def _is_json(content_type: str) -> bool:
    """Le type que FastAPI lit comme du JSON : toute casse, `application/*+json` compris."""
    kind = content_type.partition(";")[0].strip().lower()
    return kind == "application/json" or (
        kind.startswith("application/") and kind.endswith("+json")
    )


async def refuse_nul(request: Request) -> None:
    """422 pour un caractère nul, où qu'il soit : PostgreSQL ne sait pas l'enregistrer.

    Posée sur toute l'application : aucun champ n'a à y penser. Seul le corps des appels de la
    messagerie passe : elle retire elle-même les caractères cachés d'un texte collé."""
    addressed = [*request.path_params.items(), *request.query_params.multi_items()]
    found = [("query", name) for name, value in addressed if _has_nul(value)]
    # Recherche rapide d'abord : presque aucun corps ne contient cette séquence.
    cleaned_later = request.url.path.startswith("/api/messaging/")
    # Les octets nuls retirés : le même corps en UTF-16 ne passe pas à côté.
    if (
        _is_json(request.headers.get("content-type", ""))
        and not cleaned_later
        and b"\\u0000" in (body := await request.body()).replace(b"\x00", b"")
    ):
        try:
            content = json.loads(body)
        except ValueError:
            content = None  # refusé ensuite comme JSON illisible
        fields = content.items() if isinstance(content, dict) else [("", content)]
        found += [("body", str(name)) for name, value in fields if _has_nul(value)]
    if found:
        raise RequestValidationError([{"loc": loc} for loc in found])


_TOO_MANY_DIGITS = frozenset({"decimal_max_digits", "decimal_whole_digits"})


async def validation_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    """422 sans recopier la saisie : la valeur envoyée peut être sensible (montant, nom…)."""
    if not isinstance(exc, RequestValidationError):
        raise exc
    if any(detail.get("type") in _TOO_MANY_DIGITS for detail in exc.errors()):
        # Limite technique de la base, pas un plafond : dite clairement.
        too_large = {
            "code": "amount_too_large",
            "message": "Montant trop grand : trop de chiffres.",
        }
        return JSONResponse(status_code=422, content={"detail": too_large})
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


async def centimes_handler(_request: Request, exc: Exception) -> JSONResponse:
    """422 pour un montant en XAF avec des centimes, quelle que soit la page (RG-58)."""
    if not isinstance(exc, CentimesError):
        raise exc
    detail = {
        "code": "amount_centimes",
        "message": "Le franc CFA n'a pas de centimes : écrivez un montant entier.",
    }
    return JSONResponse(status_code=422, content={"detail": detail})


async def already_done_handler(_request: Request, exc: Exception) -> JSONResponse:
    """409 quand la base refuse un doublon : deux personnes ont fait le même geste au même instant.

    Rien n'est enregistré deux fois. Toute autre contrainte reste une erreur interne."""
    cause = exc.orig if isinstance(exc, IntegrityError) else None
    if not isinstance(cause, UniqueViolation):
        raise exc
    logger.warning("Doublon simultané refusé par la base : %s", cause.diag.constraint_name)
    message = "Cela vient d'être fait, peut-être par quelqu'un d'autre. Rechargez la page."
    return JSONResponse(
        status_code=409, content={"detail": {"code": "already_done", "message": message}}
    )
