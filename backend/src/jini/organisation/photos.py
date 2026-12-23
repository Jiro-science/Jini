"""Photo de l'organigramme (SPEC §6.A, ADR-0047) : facultative, choisie par la personne.

Menaces : poser la photo d'un autre (seul le compte de la session est touché, avec un fichier
qu'il a lui-même téléversé) ; faire lire un fichier quelconque par cette route (seul le fichier
désigné comme photo en cours est servi, JPEG seulement) ; révéler un lieu par les métadonnées
(un JPEG qui porte un bloc Exif ou XMP est refusé, l'interface le réencode avant l'envoi).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.db.session import db_session
from jini.files.models import StoredFile
from jini.files.routes import read_own_file, read_stored
from jini.files.types import MEDIA_TYPES, FileKind
from jini.http.file_response import VerifiedFileResponse
from jini.identity.models import User
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.organisation.models import PersonPhoto

router = APIRouter(tags=["organisation"])
DB = Annotated[Session, Depends(db_session, scope="function")]
MAX_PHOTO_BYTES = 600 * 1024
NOT_FOUND = {"code": "photo_not_found", "message": "Aucune photo."}


class PhotoIn(BaseModel):
    """Le fichier choisi, ou rien pour retirer sa photo."""

    file_id: uuid.UUID | None


class PhotoOut(BaseModel):
    photo: uuid.UUID | None


def current_photos(db: Session, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, PersonPhoto]:
    """Dernier choix de chaque personne ; celles qui ont retiré leur photo n'y sont pas."""
    rows = db.scalars(
        select(PersonPhoto)
        .where(PersonPhoto.user_id.in_(user_ids))
        .order_by(PersonPhoto.user_id, PersonPhoto.seq.desc())
        .ext(distinct_on(PersonPhoto.user_id))
    )
    return {row.user_id: row for row in rows if row.file_id is not None}


def _carries_metadata(data: bytes) -> bool:
    """Bloc APP1 (Exif, XMP) avant l'image : il peut donner le lieu et l'appareil."""
    position = 2
    while position + 4 <= len(data) and data[position] == 0xFF:
        marker = data[position + 1]
        if marker == 0xDA:  # début de l'image
            return False
        if marker == 0xE1:
            return True
        position += 2 + int.from_bytes(data[position + 2 : position + 4])
    return False


def light_photo(request: Request, db: Session, user_id: uuid.UUID, file_id: uuid.UUID) -> None:
    """Un JPEG léger, sans métadonnées, téléversé par cette personne ; sinon, refus."""
    row, data = read_own_file(request, db, user_id, file_id)
    if (
        row.kind != FileKind.JPEG.value
        or row.size_bytes > MAX_PHOTO_BYTES
        or _carries_metadata(data)
    ):
        raise HTTPException(
            status_code=422,
            detail={"code": "photo_refused", "message": "Photo JPEG légère, sans métadonnées."},
        )


@router.put("/account/photo", response_model=PhotoOut)
def set_photo(
    request: Request,
    body: PhotoIn,
    session: Annotated[CurrentSession, requires(Permission.FILES_UPLOAD, csrf=True)],
    db: DB,
) -> PhotoOut:
    if body.file_id is not None:
        light_photo(request, db, session.user_id, body.file_id)
    instant = now(request)
    photo = PersonPhoto(user_id=session.user_id, file_id=body.file_id, set_at=instant)
    db.add(photo)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="account.photo_set" if body.file_id else "account.photo_removed",
        actor_id=session.user_id,
        resource_type="user",
        resource_id=session.user_id,
        occurred_at=instant,
        context=Context(
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        ),
    )
    return PhotoOut(photo=photo.id if body.file_id else None)


@router.get("/directory/{user_id}/photo", response_class=VerifiedFileResponse)
def photo(
    request: Request,
    user_id: uuid.UUID,
    _session: Annotated[CurrentSession, requires(Permission.DIRECTORY_READ)],
    db: DB,
) -> VerifiedFileResponse:
    """Photo en cours d'une personne active. Comme l'annuaire, sa lecture n'est pas auditée."""
    person = db.get(User, user_id)
    chosen = current_photos(db, [user_id]).get(user_id)
    if person is None or person.status != "active" or chosen is None or chosen.file_id is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    stored = db.get_one(StoredFile, chosen.file_id)
    data = read_stored(request, stored)
    return VerifiedFileResponse(content=data, media_type=MEDIA_TYPES[FileKind.JPEG])
