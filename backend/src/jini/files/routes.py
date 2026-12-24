"""Téléversement et téléchargement des justificatifs (SPEC §4.7, RG-19, #21).

- **Téléversement** : `POST /api/files`, le contenu brut en corps de requête et le nom d'origine
  dans l'en-tête `X-File-Name` (encodé en URL). Taille lue sans faire confiance à
  `Content-Length` ; type réel vérifié (liste blanche) et cohérent avec l'extension ; nom
  régénéré pour le stockage ; empreinte SHA-256 ; audité.
- **Lecture** : chacun ne voit que ses fichiers (périmètre vérifié ici ; 404 sinon, sans révéler
  l'existence d'un fichier). Un module qui joint des fichiers (dépenses, patrimoine) les ouvre à
  qui voit la fiche, par ses propres routes : il vérifie le périmètre à la création du lien ET au
  téléchargement, puis passe par `issue_link`, `take_link` et `serve` ci-dessous.
- **Lien temporaire** (RG-19) : `POST /api/files/{id}/link` crée un jeton aléatoire à usage unique,
  lié à la personne, valable `file_link_seconds` ; `GET /api/files/download/{jeton}` sert le
  fichier une seule fois, dans la session de cette personne. Chaque téléchargement est audité.
"""

import asyncio
import hashlib
import logging
import secrets
import unicodedata
import uuid
from datetime import datetime, timedelta
from typing import Annotated
from urllib.parse import quote, unquote
from weakref import WeakKeyDictionary, WeakValueDictionary

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import Select, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from jini.audit.journal import Category, Context, record_event
from jini.company_settings.service import current
from jini.config import Settings
from jini.db.session import db_session, without_slot
from jini.files.models import FileLink, StoredFile
from jini.files.storage import FileStore, S3FileStore
from jini.files.types import EXTENSIONS, MEDIA_TYPES, PREVIEWABLE, FileKind, detect
from jini.http.file_response import VerifiedFileResponse
from jini.http.rate_limit import RateLimit
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, current_session, now
from jini.storage import StorageNotConfiguredError

logger = logging.getLogger("jini.files")

router = APIRouter(tags=["files"])
DB = Annotated[Session, Depends(db_session, scope="function")]
MAX_NAME = 160
NOT_FOUND = {"code": "file_not_found", "message": "Fichier introuvable."}
FORMATS = "Formats admis : PDF, JPG, PNG, HEIC, DOCX, XLSX."
# Téléversements : 30 par minute et par adresse.
MAX_UPLOADS, UPLOAD_WINDOW_SECONDS = 30, 60
# Envois lus en même temps pour une personne, silence admis, et durée totale : vingt mégaoctets
# passent encore à 200 kbit/s.
UPLOADS_AT_ONCE = 3
UPLOAD_SILENCE_SECONDS = 30.0
UPLOAD_SECONDS = 900.0

_turns: WeakKeyDictionary[
    asyncio.AbstractEventLoop, WeakValueDictionary[uuid.UUID, asyncio.Semaphore]
] = WeakKeyDictionary()


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


async def upload_rate_limit(
    request: Request, session: Annotated[CurrentSession, Depends(current_session)]
) -> None:
    """Par personne : tout un bureau partage la même adresse."""
    state = request.app.state
    limit: RateLimit | None = getattr(state, "upload_rate_limit", None)
    if limit is None:
        limit = RateLimit(MAX_UPLOADS, UPLOAD_WINDOW_SECONDS)
        state.upload_rate_limit = limit
    limit.hit(str(session.user_id))


def _store(request: Request) -> FileStore:
    """Bucket des fichiers de l'application, créé au premier usage."""
    state = request.app.state
    if state.file_store is None:
        try:
            state.file_store = S3FileStore(state.settings)
        except StorageNotConfiguredError as exc:
            logger.error("Stockage des fichiers non configuré")
            raise _refused(503, "storage_unavailable", "Réessayez plus tard.") from exc
    store: FileStore = state.file_store
    return store


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def clean_name(raw: str | None) -> tuple[str, FileKind]:
    """Nom d'origine affichable (sans chemin ni caractère de contrôle) et type annoncé."""
    if not raw:
        raise _refused(422, "file_name_missing", "Nom de fichier manquant.")
    name = unicodedata.normalize("NFC", unquote(raw))
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C").strip()
    stem, dot, extension = name.rpartition(".")
    kind = EXTENSIONS.get(extension.lower()) if dot and stem.strip() else None
    if kind is None:
        raise _refused(415, "file_type_refused", FORMATS)
    if len(name) > MAX_NAME:
        name = f"{stem[: MAX_NAME - len(extension) - 1]}.{extension}"
    return name, kind


async def read_upload(request: Request, db: Session, user_id: uuid.UUID, maximum: int) -> bytes:
    """Le contenu envoyé, lu sans garder de place ni de connexion (H1, audit du 24/12/2026).

    Quelques envois à la fois par personne : les suivants attendent leur tour. Un envoi arrêté
    trop longtemps est abandonné ; un envoi lent, lui, a le temps d'aboutir."""
    turns = _turns.setdefault(asyncio.get_running_loop(), WeakValueDictionary())
    turn = turns.setdefault(user_id, asyncio.Semaphore(UPLOADS_AT_ONCE))
    async with without_slot(request, db):
        try:
            async with asyncio.timeout(UPLOAD_SECONDS), turn:
                return await _read_body(request, maximum)
        except TimeoutError:
            raise _refused(400, "upload_too_slow", "L'envoi s'est arrêté. Recommencez.") from None


async def _read_body(request: Request, maximum: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > maximum:
        raise _refused(413, "file_too_large", "Fichier trop volumineux.")
    chunks, size = [], 0
    stream = aiter(request.stream())
    while True:
        async with asyncio.timeout(UPLOAD_SILENCE_SECONDS):
            chunk = await anext(stream, None)
        if chunk is None:
            break
        size += len(chunk)
        if size > maximum:
            raise _refused(413, "file_too_large", "Fichier trop volumineux.")
        chunks.append(chunk)
    return b"".join(chunks)


class FileOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    size_bytes: int
    uploaded_at: datetime


class FileList(BaseModel):
    files: list[FileOut]


class LinkOut(BaseModel):
    url: str
    expires_at: datetime


def file_out(row: StoredFile) -> FileOut:
    return FileOut(
        id=row.id,
        name=row.original_name,
        kind=row.kind,
        size_bytes=row.size_bytes,
        uploaded_at=row.uploaded_at,
    )


@router.post(
    "/files",
    response_model=FileOut,
    status_code=201,
    dependencies=[Depends(upload_rate_limit)],
)
async def upload(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.FILES_UPLOAD, csrf=True)],
    db: DB,
) -> FileOut:
    settings: Settings = current(request, db)
    name, announced = clean_name(request.headers.get("x-file-name"))
    data = await read_upload(request, db, session.user_id, settings.file_max_mb * 1024 * 1024)
    # Dans un fil à part. Sur le fil principal, attendre la chaîne d'audit tenue par une autre
    # requête figeait Jini pour tous : cette requête ne pouvait plus finir ni rendre la chaîne.
    return await run_in_threadpool(_keep, request, session, db, name, announced, data)


def _keep(
    request: Request,
    session: CurrentSession,
    db: Session,
    name: str,
    announced: FileKind,
    data: bytes,
) -> FileOut:
    if not data:
        raise _refused(422, "file_empty", "Fichier vide.")
    kind = detect(data)
    if kind is None:
        raise _refused(415, "file_type_refused", FORMATS)
    if kind is not announced:
        # Extension trompeuse : le nom annonce un autre type que le contenu.
        raise _refused(415, "file_type_mismatch", "Le contenu ne correspond pas à l'extension.")
    instant = now(request)
    key = f"files/{instant:%Y/%m}/{uuid.uuid4()}"
    _store(request).put(key, data, MEDIA_TYPES[kind])
    row = StoredFile(
        storage_key=key,
        original_name=name,
        kind=kind.value,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).digest(),
        uploaded_by=session.user_id,
        uploaded_at=instant,
    )
    db.add(row)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="file.uploaded",
        actor_id=session.user_id,
        resource_type="file",
        resource_id=row.id,
        occurred_at=instant,
        after={"kind": kind.value, "size_bytes": len(data)},
        context=_context(request),
    )
    return file_out(row)


def _own_file(db: Session, file_id: uuid.UUID, session: CurrentSession) -> StoredFile:
    row = db.get(StoredFile, file_id)
    if row is None or row.uploaded_by != session.user_id:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row


@router.get("/files", response_model=FileList)
def my_files(
    session: Annotated[CurrentSession, requires(Permission.FILES_READ_OWN)], db: DB
) -> FileList:
    rows = db.scalars(
        select(StoredFile)
        .where(StoredFile.uploaded_by == session.user_id)
        .order_by(StoredFile.uploaded_at.desc())
        .limit(200)
    )
    return FileList(files=[file_out(row) for row in rows])


def _token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def attached(db: Session, file_ids: Select[uuid.UUID]) -> FileList:
    """Fichiers joints à une fiche. L'appelant a déjà vérifié que la personne voit la fiche."""
    rows = db.scalars(
        select(StoredFile).where(StoredFile.id.in_(file_ids)).order_by(StoredFile.uploaded_at)
    )
    return FileList(files=[file_out(row) for row in rows])


def issue_link(
    request: Request, db: Session, user_id: uuid.UUID, file_id: uuid.UUID, base: str
) -> LinkOut:
    """Lien à usage unique, lié à la personne. L'appelant a déjà vérifié le périmètre."""
    settings: Settings = request.app.state.settings
    token = secrets.token_urlsafe(32)
    instant = now(request)
    expires = instant + timedelta(seconds=settings.file_link_seconds)
    db.add(
        FileLink(
            token_hash=_token_hash(token),
            file_id=file_id,
            user_id=user_id,
            created_at=instant,
            expires_at=expires,
        )
    )
    return LinkOut(url=f"{base}/{token}", expires_at=expires)


def take_link(request: Request, db: Session, user_id: uuid.UUID, token: str) -> FileLink:
    """Lien encore valable de cette personne, verrouillé. Jeton inconnu, d'une autre personne,
    déjà servi ou expiré : même réponse."""
    link = db.execute(
        select(FileLink).where(FileLink.token_hash == _token_hash(token)).with_for_update()
    ).scalar_one_or_none()
    if (
        link is None
        or link.user_id != user_id
        or link.used_at is not None
        or now(request) >= link.expires_at
    ):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return link


def read_stored(request: Request, row: StoredFile) -> bytes:
    """Contenu d'un fichier, empreinte revérifiée. L'appelant a déjà vérifié le périmètre."""
    data = _store(request).get(row.storage_key)
    if hashlib.sha256(data).digest() != row.sha256:
        logger.error("Fichier altéré dans le stockage : %s", row.id)
        raise _refused(409, "file_integrity_error", "Fichier indisponible.")
    return data


def serve(
    request: Request, db: Session, user_id: uuid.UUID, link: FileLink, row: StoredFile
) -> VerifiedFileResponse:
    """Consomme le lien et sert le fichier, empreinte revérifiée ; téléchargement audité."""
    instant = now(request)
    link.used_at = instant
    data = read_stored(request, row)
    record_event(
        db,
        category=Category.SECURITY,
        action="file.downloaded",
        actor_id=user_id,
        resource_type="file",
        resource_id=row.id,
        occurred_at=instant,
        after={"confidentiality": row.confidentiality},
        context=_context(request),
    )
    kind = FileKind(row.kind)
    disposition = "inline" if kind in PREVIEWABLE else "attachment"
    return VerifiedFileResponse(
        content=data,
        media_type=MEDIA_TYPES[kind],
        headers={
            # La politique de contenu de l'API (« default-src 'none' », sans cache) s'applique
            # aussi au fichier : il n'exécute rien et n'est intégré nulle part.
            "content-disposition": f"{disposition}; filename*=UTF-8''{quote(row.original_name)}",
        },
    )


@router.post("/files/{file_id}/link", response_model=LinkOut)
def create_link(
    request: Request,
    file_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.FILES_READ_OWN, csrf=True)],
    db: DB,
) -> LinkOut:
    row = _own_file(db, file_id, session)
    return issue_link(request, db, session.user_id, row.id, "/api/files/download")


@router.get("/files/download/{token}", response_class=VerifiedFileResponse)
def download(
    request: Request,
    token: str,
    session: Annotated[CurrentSession, requires(Permission.FILES_READ_OWN)],
    db: DB,
) -> VerifiedFileResponse:
    link = take_link(request, db, session.user_id, token)
    return serve(request, db, session.user_id, link, _own_file(db, link.file_id, session))


def read_own_file(
    request: Request, db: Session, user_id: uuid.UUID, file_id: uuid.UUID
) -> tuple[StoredFile, bytes]:
    """Contenu d'un fichier de la personne (périmètre, #21), empreinte revérifiée.
    404 pour le fichier d'autrui ; sert aux imports (registre du capital)."""
    row = db.get(StoredFile, file_id)
    if row is None or row.uploaded_by != user_id:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row, read_stored(request, row)
