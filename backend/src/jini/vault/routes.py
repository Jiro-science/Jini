"""Coffre-fort documentaire : routes (SPEC §6.F, lot 6).

- `GET /api/vault` : les documents en vigueur que la personne peut voir (policies.vault), avec
  leur échéance, et leurs versions précédentes.
- `POST /api/vault` : la finance ou le Président ajoutent un document à partir d'un fichier
  qu'ils ont téléversé ; `replaces_id` en fait la nouvelle version d'un document.
- `POST /api/vault/{id}/link` : lien temporaire, à usage unique ; la consultation est auditée.
- `GET /api/vault/download/{token}` : le fichier, empreinte revérifiée ; téléchargement audité.
Un document invisible reste introuvable (404). Rien ne s'efface.
"""

import hashlib
import secrets
import uuid
from datetime import date, datetime, timedelta
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.models import Shareholder
from jini.company_settings.service import current
from jini.config import Settings
from jini.db.session import db_session
from jini.files.models import FileLink, StoredFile
from jini.files.routes import _store
from jini.files.types import MEDIA_TYPES, PREVIEWABLE, FileKind
from jini.http.file_response import VerifiedFileResponse
from jini.identity.permissions import Permission, requires, roles_of
from jini.identity.roles import Capacity, Function
from jini.identity.sessions import CurrentSession, now
from jini.policies import vault as policy
from jini.vault.models import VaultDocument

router = APIRouter(tags=["vault"])
DB = Annotated[Session, Depends(db_session)]
NOT_FOUND = {"code": "document_not_found", "message": "Document introuvable."}
MANAGEMENT = frozenset({Function.PRESIDENT, Function.GENERAL_MANAGER, Function.FINANCE})
MANAGERS = frozenset({Function.PRESIDENT, Function.FINANCE})


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _viewer(db: Session, user_id: uuid.UUID, at: datetime) -> policy.Viewer:
    roles = roles_of(db, user_id, at)
    shareholder = (
        Capacity.EXTERNAL_SHAREHOLDER in roles.capacities
        or db.scalar(select(Shareholder.id).where(Shareholder.user_id == user_id)) is not None
    )
    return policy.Viewer(
        management=bool(roles.functions & MANAGEMENT),
        founder=Capacity.FOUNDER in roles.capacities,
        shareholder=shareholder and bool(roles.capacities),
        manager=bool(roles.functions & MANAGERS),
    )


def _token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


class VersionOut(BaseModel):
    id: uuid.UUID
    added_at: datetime


class DocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    category: str
    confidentiality: str
    expires_on: date | None
    expiry: str  # none, valid, expiring, expired
    note: str | None
    added_at: datetime
    previous: list[VersionOut]


class VaultView(BaseModel):
    documents: list[DocumentOut]
    can_add: bool
    levels: list[str]
    categories: list[str]
    alert_days: int


class DocumentIn(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    category: str = Field(max_length=32)
    confidentiality: str = Field(max_length=32)
    file_id: uuid.UUID
    expires_on: date | None = None
    note: str | None = Field(default=None, max_length=1000)
    replaces_id: uuid.UUID | None = None


class LinkOut(BaseModel):
    url: str
    expires_at: datetime


def _visible(db: Session, viewer: policy.Viewer) -> list[VaultDocument]:
    rows = db.scalars(select(VaultDocument).order_by(VaultDocument.added_at.desc()))
    return [row for row in rows if policy.may_see(viewer, row.confidentiality)]


def _view(db: Session, viewer: policy.Viewer, today: date, alert_days: int) -> VaultView:
    rows = _visible(db, viewer)
    replaced = {row.replaces_id: row.id for row in rows if row.replaces_id is not None}
    by_id = {row.id: row for row in rows}
    documents = []
    for row in rows:
        if row.id in replaced:
            continue  # remplacé : affiché comme version précédente de son successeur
        previous, cursor = [], row.replaces_id
        while cursor is not None and cursor in by_id:
            older = by_id[cursor]
            previous.append(VersionOut(id=older.id, added_at=older.added_at))
            cursor = older.replaces_id
        documents.append(
            DocumentOut(
                id=row.id,
                title=row.title,
                category=row.category,
                confidentiality=row.confidentiality,
                expires_on=row.expires_on,
                expiry=policy.expiry_status(row.expires_on, today, alert_days),
                note=row.note,
                added_at=row.added_at,
                previous=previous,
            )
        )
    return VaultView(
        documents=documents,
        can_add=viewer.manager,
        levels=[lv for lv in policy.LEVELS if policy.may_see(viewer, lv)] if viewer.manager else [],
        categories=list(policy.CATEGORIES) if viewer.manager else [],
        alert_days=alert_days,
    )


@router.get("/vault", response_model=VaultView)
def vault(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.VAULT_USE)],
    db: DB,
) -> VaultView:
    instant = now(request)
    alert_days = int(current(request, db).vault_expiry_alert_days)
    return _view(db, _viewer(db, session.user_id, instant), instant.date(), alert_days)


@router.post("/vault", response_model=DocumentOut, status_code=201)
def add_document(
    request: Request,
    body: DocumentIn,
    session: Annotated[CurrentSession, requires(Permission.VAULT_USE, csrf=True)],
    db: DB,
) -> DocumentOut:
    instant = now(request)
    viewer = _viewer(db, session.user_id, instant)
    decision = policy.may_add(viewer, body.category, body.confidentiality)
    if not decision.allowed:
        raise _refused(403, "vault_add_refused", decision.reason or "Ajout refusé.")
    # Un seul ajout à la fois : la version remplacée se vérifie sur l'état le plus récent.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('jini.vault', 0))"))
    stored = db.get(StoredFile, body.file_id)
    if stored is None or stored.uploaded_by != session.user_id:
        raise _refused(404, "file_not_found", "Fichier introuvable.")
    if db.scalar(select(VaultDocument.id).where(VaultDocument.file_id == body.file_id)):
        raise _refused(409, "vault_file_used", "Ce fichier est déjà au coffre-fort.")
    if body.replaces_id is not None:
        older = db.get(VaultDocument, body.replaces_id)
        if older is None or not policy.may_see(viewer, older.confidentiality):
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        newer = db.scalar(
            select(VaultDocument.id).where(VaultDocument.replaces_id == body.replaces_id)
        )
        if newer is not None or older.category != body.category:
            raise _refused(409, "vault_version_refused", "Version impossible.")
    row = VaultDocument(
        title=body.title.strip(),
        category=body.category,
        confidentiality=body.confidentiality,
        file_id=body.file_id,
        expires_on=body.expires_on,
        note=(body.note or "").strip() or None,
        replaces_id=body.replaces_id,
        added_by=session.user_id,
        added_at=instant,
    )
    db.add(row)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="vault.document_added",
        actor_id=session.user_id,
        resource_type="vault_document",
        resource_id=row.id,
        occurred_at=instant,
        after={
            "category": row.category,
            "confidentiality": row.confidentiality,
            "file_id": row.file_id,
            "replaces_id": row.replaces_id,
        },
        context=_context(request),
    )
    alert_days = int(current(request, db).vault_expiry_alert_days)
    return DocumentOut(
        id=row.id,
        title=row.title,
        category=row.category,
        confidentiality=row.confidentiality,
        expires_on=row.expires_on,
        expiry=policy.expiry_status(row.expires_on, instant.date(), alert_days),
        note=row.note,
        added_at=row.added_at,
        previous=[],
    )


@router.post("/vault/{document_id}/link", response_model=LinkOut)
def create_link(
    request: Request,
    document_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.VAULT_USE, csrf=True)],
    db: DB,
) -> LinkOut:
    instant = now(request)
    row = db.get(VaultDocument, document_id)
    if row is None or not policy.may_see(
        _viewer(db, session.user_id, instant), row.confidentiality
    ):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    settings: Settings = request.app.state.settings
    token = secrets.token_urlsafe(32)
    expires = instant + timedelta(seconds=settings.file_link_seconds)
    db.add(
        FileLink(
            token_hash=_token_hash(token),
            file_id=row.file_id,
            user_id=session.user_id,
            created_at=instant,
            expires_at=expires,
        )
    )
    # Chaque consultation est auditée (§6.F).
    record_event(
        db,
        category=Category.SECURITY,
        action="vault.consulted",
        actor_id=session.user_id,
        resource_type="vault_document",
        resource_id=row.id,
        occurred_at=instant,
        after={"confidentiality": row.confidentiality},
        context=_context(request),
    )
    return LinkOut(url=f"/api/vault/download/{token}", expires_at=expires)


@router.get("/vault/download/{token}", response_class=VerifiedFileResponse)
def download(
    request: Request,
    token: str,
    session: Annotated[CurrentSession, requires(Permission.VAULT_USE)],
    db: DB,
) -> VerifiedFileResponse:
    instant = now(request)
    link = db.execute(
        select(FileLink).where(FileLink.token_hash == _token_hash(token)).with_for_update()
    ).scalar_one_or_none()
    document = (
        db.scalar(select(VaultDocument).where(VaultDocument.file_id == link.file_id))
        if link is not None
        else None
    )
    # Jeton inconnu, d'une autre personne, déjà servi, expiré, ou droits perdus : même réponse.
    if (
        link is None
        or document is None
        or link.user_id != session.user_id
        or link.used_at is not None
        or instant >= link.expires_at
        or not policy.may_see(_viewer(db, session.user_id, instant), document.confidentiality)
    ):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    stored = db.get(StoredFile, document.file_id)
    if stored is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    link.used_at = instant
    data = _store(request).get(stored.storage_key)
    if hashlib.sha256(data).digest() != stored.sha256:
        raise _refused(409, "file_integrity_error", "Fichier indisponible.")
    record_event(
        db,
        category=Category.SECURITY,
        action="file.downloaded",
        actor_id=session.user_id,
        resource_type="vault_document",
        resource_id=document.id,
        occurred_at=instant,
        after={"confidentiality": document.confidentiality},
        context=_context(request),
    )
    kind = FileKind(stored.kind)
    disposition = "inline" if kind in PREVIEWABLE else "attachment"
    return VerifiedFileResponse(
        content=data,
        media_type=MEDIA_TYPES[kind],
        headers={
            "content-disposition": f"{disposition}; filename*=UTF-8''{quote(stored.original_name)}",
        },
    )
