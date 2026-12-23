"""Réponse binaire d'un fichier vérifié (#21).

Seule exception, avec les redirections, au schéma de réponse Pydantic exigé par
`jini.http.route_check` : le contenu est un justificatif dont le type réel et l'empreinte ont été
vérifiés, servi après contrôle des droits et du périmètre.
"""

from fastapi import Response
from fastapi.responses import StreamingResponse


class VerifiedFileResponse(Response):
    """Contenu d'un fichier de la liste blanche, servi par un lien temporaire (RG-19)."""


class EventStreamResponse(StreamingResponse):
    """Flux d'événements (SSE) de la messagerie : que des identifiants, jamais de contenu."""

    media_type = "text/event-stream"


class TemplateFileResponse(Response):
    """Modèle Word ou classeur type produit par Jini, sans fichier d'origine : téléchargement."""


class EncryptedWorkbookResponse(Response):
    """Classeur Excel chiffré par mot de passe (export du registre, SPEC §6.B), jamais en cache."""

    media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
