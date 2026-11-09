"""Identifiant de requête et gestion globale des erreurs.

Chaque requête reçoit un identifiant aléatoire (jamais celui fourni par le client), renvoyé dans
l'en-tête X-Request-ID et repris dans les journaux. Une erreur inattendue renvoie un message
générique et cet identifiant ; le détail (trace, message interne) ne va que dans les journaux.
"""

import json
import logging
import time
import uuid
from contextvars import ContextVar

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

journal = logging.getLogger("jini.requete")
journal_acces = logging.getLogger("jini.acces")

identifiant_requete: ContextVar[str | None] = ContextVar("identifiant_requete", default=None)

MESSAGE_ERREUR_INTERNE = "Erreur interne. Réessayez plus tard."


class GestionRequete:
    """Middleware ASGI : identifiant de requête, erreurs inattendues converties en 500 générique."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        identifiant = uuid.uuid4().hex
        jeton = identifiant_requete.set(identifiant)
        debut = time.perf_counter()
        reponse_commencee = False
        statut = 500

        async def envoyer(message: Message) -> None:
            nonlocal reponse_commencee, statut
            if message["type"] == "http.response.start":
                reponse_commencee = True
                statut = message["status"]
                autres = [
                    (nom, valeur)
                    for nom, valeur in message.get("headers", [])
                    if nom.lower() != b"x-request-id"
                ]
                message["headers"] = [*autres, (b"x-request-id", identifiant.encode())]
            await send(message)

        try:
            await self.app(scope, receive, envoyer)
        except Exception:
            journal.exception("Erreur inattendue", extra={"request_id": identifiant})
            if reponse_commencee:
                raise
            corps = json.dumps(
                {"detail": MESSAGE_ERREUR_INTERNE, "reference": identifiant}, ensure_ascii=False
            ).encode()
            await envoyer(
                {
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(corps)).encode()),
                    ],
                }
            )
            await envoyer({"type": "http.response.body", "body": corps})
        finally:
            # Chemin sans paramètres d'URL (ils peuvent contenir des jetons) ; ni IP ni corps.
            journal_acces.info(
                "requête",
                extra={
                    "request_id": identifiant,
                    "methode": scope["method"],
                    "chemin": scope["path"],
                    "statut": statut,
                    "duree_ms": round((time.perf_counter() - debut) * 1000, 1),
                },
            )
            identifiant_requete.reset(jeton)


async def erreur_de_validation(_requete: Request, erreur: Exception) -> JSONResponse:
    """422 sans recopier la saisie : la valeur envoyée peut être sensible (montant, nom…)."""
    if not isinstance(erreur, RequestValidationError):
        raise erreur
    champs = [
        {
            "champ": ".".join(str(partie) for partie in detail.get("loc", ())),
            "message": "Valeur invalide pour ce champ.",
        }
        for detail in erreur.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": champs})
