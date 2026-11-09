"""Outils ASGI partagés par les middlewares du socle HTTP."""

import json
from collections.abc import Mapping

from starlette.types import Message, Send


def remplacer_entetes(message: Message, entetes: Mapping[str, str]) -> None:
    """Pose les en-têtes donnés sur un message « http.response.start », en remplaçant l'existant."""
    noms = {nom.lower() for nom in entetes}
    conserves = [
        (nom, valeur)
        for nom, valeur in message.get("headers", [])
        if nom.decode("latin-1").lower() not in noms
    ]
    message["headers"] = conserves + [
        (nom.encode("latin-1"), valeur.encode("latin-1")) for nom, valeur in entetes.items()
    ]


async def envoyer_json(send: Send, statut: int, contenu: object) -> None:
    """Envoie une réponse JSON complète, sans passer par le routeur."""
    corps = json.dumps(contenu, ensure_ascii=False).encode()
    await send(
        {
            "type": "http.response.start",
            "status": statut,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(corps)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": corps})
