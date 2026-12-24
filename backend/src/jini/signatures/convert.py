"""Mettre un document en PDF avant de le faire signer (SPEC §6.H) : Word, Excel ou photo.

La conversion est faite par Gotenberg, un service interne sans accès à internet. Seul un fichier
de la personne, déjà vérifié à son téléversement (type réel, sans macro), y est envoyé ; l'adresse
du service vient de la configuration, jamais de la requête. Le résultat est un nouveau fichier :
l'original reste tel quel.
"""

import logging
import uuid
from pathlib import PurePath
from typing import Annotated

import httpx2 as httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.config import Settings
from jini.db.session import db_session
from jini.files.routes import FileOut, file_out, read_own_file, upload_rate_limit
from jini.files.types import MEDIA_TYPES, FileKind
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.signatures.seal import readable
from jini.signatures.service import context, store_pdf

logger = logging.getLogger("jini.signatures")

router = APIRouter(tags=["signatures"])
DB = Annotated[Session, Depends(db_session, scope="function")]
CONVERTIBLE = (FileKind.DOCX, FileKind.XLSX, FileKind.JPEG, FileKind.PNG)
MAX_PDF_BYTES = 50 * 1024 * 1024


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def convert(settings: Settings, data: bytes, kind: FileKind) -> bytes:
    """PDF rendu par Gotenberg. Le nom d'origine ne lui est pas transmis."""
    if not settings.gotenberg_url:
        raise _refused(503, "conversion_unavailable", "La conversion n'est pas disponible.")
    extension = {FileKind.JPEG: "jpg"}.get(kind, kind.value)
    try:
        response = httpx.post(
            f"{settings.gotenberg_url.rstrip('/')}/forms/libreoffice/convert",
            files={"files": (f"document.{extension}", data, MEDIA_TYPES[kind])},
            timeout=60,
        )
    except httpx.HTTPError as exc:
        logger.error("Conversion en PDF injoignable : %s", type(exc).__name__)
        raise _refused(503, "conversion_unavailable", "Réessayez dans un instant.") from exc
    pdf = response.content
    if response.status_code != 200 or len(pdf) > MAX_PDF_BYTES or not readable(pdf):
        logger.warning("Conversion en PDF refusée : statut %s", response.status_code)
        raise _refused(422, "conversion_failed", "Ce document ne se convertit pas en PDF.")
    return pdf


@router.post(
    "/signatures/prepare/{file_id}",
    response_model=FileOut,
    dependencies=[Depends(upload_rate_limit)],
)
def prepare(
    request: Request,
    file_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.SIGNATURES_SEND, csrf=True)],
    db: DB,
) -> FileOut:
    """Version PDF d'un fichier de la personne ; un PDF est rendu tel quel."""
    row, data = read_own_file(request, db, session.user_id, file_id)
    kind = FileKind(row.kind)
    if kind is FileKind.PDF:
        return file_out(row)
    if kind not in CONVERTIBLE:
        raise _refused(
            422, "conversion_failed", "Ce format ne se signe pas : PDF, Word, Excel, JPG ou PNG."
        )
    settings: Settings = request.app.state.settings
    at = now(request)
    pdf = convert(settings, data, kind)
    name = f"{PurePath(row.original_name).stem[:150]}.pdf"
    stored = store_pdf(request, db, pdf, name, session.user_id, at)
    record_event(
        db,
        category=Category.BUSINESS,
        action="file.converted",
        actor_id=session.user_id,
        resource_type="file",
        resource_id=stored.id,
        occurred_at=at,
        after={"source_id": row.id},
        context=context(request),
    )
    return file_out(stored)
