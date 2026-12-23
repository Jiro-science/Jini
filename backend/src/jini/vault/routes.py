"""Coffre-fort documentaire : routes (SPEC §6.F, lot 6).

- `GET /api/vault` : les documents en vigueur que la personne peut voir (policies.vault), avec
  leur échéance et leurs versions précédentes ; pour qui ajoute, les rôles, pôles et personnes
  à choisir et le public proposé par catégorie.
- `POST /api/vault` : la finance ou le Président ajoutent un document à partir d'un fichier
  qu'ils ont téléversé, avec son public (rôles, pôles, personnes) ; `replaces_id` en fait la
  nouvelle version d'un document.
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

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.company_settings.service import current
from jini.config import Settings
from jini.dates import EntryDate, local_day
from jini.db.session import db_session
from jini.entries import EntryModel
from jini.files.models import FileLink, StoredFile
from jini.files.routes import _store
from jini.files.types import MEDIA_TYPES, PREVIEWABLE, FileKind
from jini.http.file_response import VerifiedFileResponse
from jini.identity.models import FunctionAssignment, User
from jini.identity.permissions import Permission, Roles, requires, roles_of, session_roles
from jini.identity.sessions import CurrentSession, now
from jini.organisation.models import Department, PersonProfile
from jini.policies import vault as policy
from jini.vault.models import VaultAudience, VaultDocument
from jini.vault.reading_models import MyReadingOut, ReadingOut

router = APIRouter(tags=["vault"])
DB = Annotated[Session, Depends(db_session, scope="function")]
NOT_FOUND = {"code": "document_not_found", "message": "Document introuvable."}


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _viewer(db: Session, session: CurrentSession, at: datetime) -> policy.Viewer:
    """Qui je suis pour le coffre-fort : sans passkey, un rôle sensible n'y a que le périmètre
    d'un employé (audit E1)."""
    return _viewer_for(db, session.user_id, at, session_roles(db, session, at))


def _viewer_for(
    db: Session, user_id: uuid.UUID, at: datetime, roles: Roles | None = None
) -> policy.Viewer:
    """Une autre personne (destinataire d'une lecture demandée, membre d'un pôle) : ses rôles."""
    if roles is None:
        roles = roles_of(db, user_id, at)
    departments = frozenset(
        d
        for d in db.scalars(
            select(FunctionAssignment.department_id).where(
                FunctionAssignment.user_id == user_id,
                FunctionAssignment.department_id.is_not(None),
                FunctionAssignment.started_at <= at,
                or_(FunctionAssignment.ended_at.is_(None), FunctionAssignment.ended_at > at),
            )
        )
        if d is not None
    )
    return policy.Viewer(
        id=user_id,
        roles=frozenset(
            {*(f.value for f in roles.functions), *(c.value for c in roles.capacities)}
        ),
        departments=departments if roles.functions else frozenset(),
    )


def _audiences(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, policy.Audience]:
    found: dict[uuid.UUID, tuple[set[str], set[uuid.UUID], set[uuid.UUID]]] = {}
    if ids:
        for row in db.scalars(select(VaultAudience).where(VaultAudience.document_id.in_(ids))):
            roles, deps, people = found.setdefault(row.document_id, (set(), set(), set()))
            if row.role:
                roles.add(row.role)
            if row.department_id:
                deps.add(row.department_id)
            if row.user_id:
                people.add(row.user_id)
    return {
        k: policy.Audience(frozenset(r), frozenset(d), frozenset(p))
        for k, (r, d, p) in found.items()
    }


def _policy_doc(row: VaultDocument, audience: policy.Audience | None) -> policy.Document:
    return policy.Document(
        row.category,
        row.added_by,
        audience,
        row.confidentiality,
        row.concerns_user_id,
        row.sensitive,
    )


def _can_see(db: Session, viewer: policy.Viewer, row: VaultDocument) -> bool:
    audience = _audiences(db, [row.id]).get(row.id)
    return policy.may_see(viewer, _policy_doc(row, audience if row.audience_set else None))


def _token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


class VersionOut(BaseModel):
    id: uuid.UUID
    added_at: datetime


class Option(BaseModel):
    id: uuid.UUID
    name: str


class AudienceOut(BaseModel):
    roles: list[str]
    departments: list[str]
    people: list[str]


class DocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    category: str
    # Public : montré à qui ajoute des documents et aux fondateurs ; None pour les autres.
    audience: AudienceOut | None
    # Documents rangés avant le réglage par public : leur niveau ; sinon « audience ».
    confidentiality: str
    # Document personnel : la personne concernée (nom), visible de qui voit le document.
    concerns: str | None
    sensitive: bool
    expires_on: date | None
    expiry: str  # none, valid, expiring, expired
    note: str | None
    added_at: datetime
    previous: list[VersionOut]
    # Tâches de lecture (#169) : mes demandes sur ce document (qui a lu), celle qui m'attend,
    # et si je peux en demander une.
    readings: list[ReadingOut] = []
    my_reading: MyReadingOut | None = None
    can_request_reading: bool = False


class VaultView(BaseModel):
    documents: list[DocumentOut]
    can_add: bool
    categories: list[str]
    roles: list[str]
    departments: list[Option]
    people: list[Option]
    suggested: dict[str, list[str]]
    # Catégories sensibles par défaut (case pré-cochée à l'ajout).
    sensitive_by_default: list[str]
    alert_days: int


class DocumentIn(EntryModel):
    title: str = Field(min_length=2, max_length=160)
    category: str = Field(max_length=32)
    roles: list[str] = Field(default_factory=list, max_length=len(policy.ROLES))
    department_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    person_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    # Document personnel : la personne concernée (toujours exigée pour une pièce d'identité ou
    # un contrat de travail).
    concerns_user_id: uuid.UUID | None = None
    # Sensible : jamais ouvert à tous ni à tous les employés ; vide : selon la catégorie.
    sensitive: bool | None = None
    file_id: uuid.UUID
    expires_on: EntryDate | None = None
    note: str | None = Field(default=None, max_length=1000)
    replaces_id: uuid.UUID | None = None


class LinkOut(BaseModel):
    url: str
    expires_at: datetime


def _names(db: Session) -> tuple[dict[uuid.UUID, str], dict[uuid.UUID, str]]:
    people = {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
            .join(User, User.id == PersonProfile.user_id)
            .where(User.status == "active")
        )
    }
    departments = {
        d: name
        for d, name in db.execute(select(Department.id, Department.name).where(Department.active))
    }
    return people, departments


def _out(
    row: VaultDocument,
    audience: policy.Audience | None,
    expiry: str,
    previous: list[VersionOut],
    shown: bool,
    names: tuple[dict[uuid.UUID, str], dict[uuid.UUID, str]],
) -> DocumentOut:
    people, departments = names
    return DocumentOut(
        id=row.id,
        title=row.title,
        category=row.category,
        audience=AudienceOut(
            roles=sorted(audience.roles),
            departments=sorted(departments.get(d, "") for d in audience.departments),
            people=sorted(people.get(u, "") for u in audience.people),
        )
        if shown and audience is not None
        else None,
        confidentiality="audience" if row.audience_set else row.confidentiality,
        concerns=people.get(row.concerns_user_id) if row.concerns_user_id else None,
        sensitive=row.sensitive,
        expires_on=row.expires_on,
        expiry=expiry,
        note=row.note,
        added_at=row.added_at,
        previous=previous,
    )


def _view(
    db: Session,
    viewer: policy.Viewer,
    today: date,
    alert_days: int,
    department: uuid.UUID | None = None,
) -> VaultView:
    rows = list(db.scalars(select(VaultDocument).order_by(VaultDocument.added_at.desc())))
    audiences = _audiences(db, [r.id for r in rows])

    def audience_of(row: VaultDocument) -> policy.Audience | None:
        return audiences.get(row.id, policy.Audience()) if row.audience_set else None

    rows = [r for r in rows if policy.may_see(viewer, _policy_doc(r, audience_of(r)))]
    replaced = {row.replaces_id for row in rows if row.replaces_id is not None}
    by_id = {row.id: row for row in rows}
    shown = viewer.manager or viewer.founder
    names = _names(db)
    documents = []
    for row in rows:
        if row.id in replaced:
            continue  # remplacé : affiché comme version précédente de son successeur
        if department is not None and not (
            # Le public d'un document ne se devine pas : son pôle, ou qui voit déjà les publics.
            (shown or department in viewer.departments)
            and department in (audience_of(row) or policy.Audience()).departments
        ):
            continue
        previous, cursor = [], row.replaces_id
        while cursor is not None and cursor in by_id:
            older = by_id[cursor]
            previous.append(VersionOut(id=older.id, added_at=older.added_at))
            cursor = older.replaces_id
        expiry = policy.expiry_status(row.expires_on, today, alert_days)
        documents.append(_out(row, audience_of(row), expiry, previous, shown, names))
    from jini.vault.readings import may_ask, readings_for  # import tardif : le module lit celui-ci

    mine, pending = readings_for(db, viewer.id, [d.id for d in documents])
    for document in documents:
        document.readings = mine.get(document.id, [])
        document.my_reading = pending.get(document.id)
        document.can_request_reading = may_ask(viewer, by_id[document.id])
    people, departments = names if viewer.manager else ({}, {})
    return VaultView(
        documents=documents,
        can_add=viewer.manager,
        categories=list(policy.CATEGORIES) if viewer.manager else [],
        roles=list(policy.ROLES) if viewer.manager else [],
        departments=[
            Option(id=k, name=v) for k, v in sorted(departments.items(), key=lambda i: i[1])
        ],
        people=[Option(id=k, name=v) for k, v in sorted(people.items(), key=lambda i: i[1])],
        suggested={k: list(v) for k, v in policy.SUGGESTED.items()} if viewer.manager else {},
        sensitive_by_default=sorted(policy.SENSITIVE_BY_DEFAULT) if viewer.manager else [],
        alert_days=alert_days,
    )


@router.get("/vault", response_model=VaultView)
def vault(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.VAULT_USE)],
    db: DB,
    department: Annotated[uuid.UUID | None, Query()] = None,
) -> VaultView:
    """`department` réduit la liste aux documents partagés avec un pôle."""
    instant = now(request)
    alert_days = int(current(request, db).vault_expiry_alert_days)
    return _view(db, _viewer(db, session, instant), local_day(instant), alert_days, department)


@router.post("/vault", response_model=DocumentOut, status_code=201)
def add_document(
    request: Request,
    body: DocumentIn,
    session: Annotated[CurrentSession, requires(Permission.VAULT_USE, csrf=True)],
    db: DB,
) -> DocumentOut:
    instant = now(request)
    viewer = _viewer(db, session, instant)
    sensitive = (
        body.sensitive
        if body.sensitive is not None
        else body.category in policy.SENSITIVE_BY_DEFAULT or body.concerns_user_id is not None
    )
    decision = policy.may_add(viewer, body.category, body.roles, body.concerns_user_id, sensitive)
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
        if older is None or not _can_see(db, viewer, older):
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        newer = db.scalar(
            select(VaultDocument.id).where(VaultDocument.replaces_id == body.replaces_id)
        )
        if newer is not None or older.category != body.category:
            raise _refused(409, "vault_version_refused", "Version impossible.")
    known_departments = set(
        db.scalars(select(Department.id).where(Department.id.in_(body.department_ids)))
    )
    wanted = set(body.person_ids) | ({body.concerns_user_id} if body.concerns_user_id else set())
    known_people = set(db.scalars(select(User.id).where(User.id.in_(wanted))))
    if known_departments != set(body.department_ids) or known_people != wanted:
        raise _refused(422, "vault_audience_unknown", "Pôle ou personne inconnu.")
    audience = policy.Audience(
        frozenset(body.roles), frozenset(known_departments), frozenset(body.person_ids)
    )
    row = VaultDocument(
        title=body.title.strip(),
        category=body.category,
        # Niveau le plus fermé pour le code précédent ; le public fait foi (`audience_set`).
        confidentiality="founders",
        audience_set=True,
        file_id=body.file_id,
        concerns_user_id=body.concerns_user_id,
        sensitive=sensitive,
        expires_on=body.expires_on,
        note=(body.note or "").strip() or None,
        replaces_id=body.replaces_id,
        added_by=session.user_id,
        added_at=instant,
    )
    db.add(row)
    db.flush()
    for role in sorted(audience.roles):
        db.add(VaultAudience(document_id=row.id, role=role))
    for department_id in audience.departments:
        db.add(VaultAudience(document_id=row.id, department_id=department_id))
    for user_id in audience.people:
        db.add(VaultAudience(document_id=row.id, user_id=user_id))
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
            "roles": len(audience.roles),
            "everyone": "all" in audience.roles,
            "departments": len(audience.departments),
            "people": len(audience.people),
            "personal": body.concerns_user_id is not None,
            "sensitive": sensitive,
            "file_id": row.file_id,
            "replaces_id": row.replaces_id,
        },
        context=_context(request),
    )
    alert_days = int(current(request, db).vault_expiry_alert_days)
    expiry = policy.expiry_status(row.expires_on, local_day(instant), alert_days)
    return _out(row, audience, expiry, [], True, _names(db))


@router.post("/vault/{document_id}/link", response_model=LinkOut)
def create_link(
    request: Request,
    document_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.VAULT_USE, csrf=True)],
    db: DB,
) -> LinkOut:
    instant = now(request)
    row = db.get(VaultDocument, document_id)
    if row is None or not _can_see(db, _viewer(db, session, instant), row):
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
        or not _can_see(db, _viewer(db, session, instant), document)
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
