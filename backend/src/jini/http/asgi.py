"""Outils ASGI partagés par les middlewares du socle HTTP."""

import json
from collections.abc import Mapping

from starlette.types import Message, Send


def replace_headers(message: Message, headers: Mapping[str, str]) -> None:
    """Pose les en-têtes donnés sur un message « http.response.start », en remplaçant l'existant."""
    names = {name.lower() for name in headers}
    kept = [
        (name, value)
        for name, value in message.get("headers", [])
        if name.decode("latin-1").lower() not in names
    ]
    message["headers"] = kept + [
        (name.encode("latin-1"), value.encode("latin-1")) for name, value in headers.items()
    ]


async def send_json(send: Send, status: int, content: object) -> None:
    """Envoie une réponse JSON complète, sans passer par le routeur."""
    body = json.dumps(content, ensure_ascii=False).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
