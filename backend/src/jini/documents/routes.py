"""Modèles de documents : routes (SPEC §6.H, RG-28, ADR-0048).

- `GET /api/templates` : les modèles, leur version, leur statut et leurs champs, avec ce que Jini
  sait déjà préremplir (entreprise, représentant, personnes de l'annuaire).
- `GET /api/templates/{code}/file` : le DOCX à modifier dans Word.
- `POST /api/templates` : un nouveau modèle, ou la version suivante d'un modèle, depuis un DOCX
  téléversé par la personne. Elle commence toujours provisoire.
- `POST /api/templates/{code}/validate` : le Président valide la version en cours.
- `POST /api/templates/{code}/from-register` : un acte rempli depuis une cession ou une décision.
- `POST /api/templates/{code}/documents` : le PDF rempli, avec le filigrane « PROVISOIRE » tant
  que la version n'est pas validée. Il appartient à la personne, qui le lit, le range dans
  « Documents » ou le fait signer.

Menaces : modèle piégé (lu et restreint par `engine`, converti sans internet) ; texte injecté par
une valeur (échappée) ; modèle validé par celui qui n'en a pas le droit (permission à part).
Le modèle de fiche de paie se modifie ici mais ne se remplit que par la paie.
"""

import hashlib
import re
import unicodedata
import uuid
from datetime import datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.company_settings.service import current
from jini.config import Settings
from jini.db.session import db_session
from jini.documents import engine, registers
from jini.documents.builtin import BUILTINS, BY_CODE, PAYSLIP, build
from jini.documents.models import GeneratedDocument, TemplateVersion
from jini.entries import EntryModel
from jini.files.models import StoredFile
from jini.files.routes import FileOut, file_out, read_own_file, read_stored, upload_rate_limit
from jini.files.types import MEDIA_TYPES, FileKind
from jini.http.file_response import TemplateFileResponse
from jini.identity.models import FunctionAssignment, User
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.organisation.models import Department, PersonProfile
from jini.signatures.convert import convert
from jini.signatures.service import context, store_pdf
from jini.signatures.stamp import watermark

router = APIRouter(tags=["templates"])
DB = Annotated[Session, Depends(db_session, scope="function")]
WATERMARK = "PROVISOIRE, à valider"
NOT_FOUND = {"code": "template_not_found", "message": "Modèle introuvable."}


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


class FieldOut(BaseModel):
    name: str
    label: str
    kind: str


class TemplateOut(BaseModel):
    code: str
    name: str
    help: str
    version: int
    status: str
    payslip: bool
    source: str | None
    fields: list[FieldOut]
    updated_at: datetime | None


class PersonHint(BaseModel):
    """De quoi préremplir les champs « …_employe » : l'annuaire, rien de plus."""

    user_id: uuid.UUID
    name: str
    department: str | None


class TemplateList(BaseModel):
    templates: list[TemplateOut]
    can_validate: bool
    company: str
    representative: str | None
    people: list[PersonHint]


class TemplateIn(EntryModel):
    file_id: uuid.UUID
    # Modèle existant dont c'est la version suivante ; vide : un nouveau modèle.
    code: str | None = Field(default=None, max_length=40)
    name: str = Field(min_length=2, max_length=80)
    rationale: str = Field(min_length=3, max_length=500)


class ValidateIn(EntryModel):
    version: int
    rationale: str = Field(min_length=3, max_length=500)


class SourceIn(BaseModel):
    source_id: uuid.UUID


class DocumentIn(EntryModel):
    title: str = Field(min_length=2, max_length=160)
    values: dict[str, str] = Field(max_length=engine.MAX_FIELDS)


def latest(db: Session, code: str) -> TemplateVersion | None:
    return db.scalar(
        select(TemplateVersion)
        .where(TemplateVersion.code == code)
        .order_by(TemplateVersion.seq.desc())
        .limit(1)
    )


def content(request: Request, db: Session, code: str) -> tuple[bytes, TemplateVersion | None]:
    """DOCX en vigueur d'un modèle et sa version (None : modèle de départ)."""
    return _content_of(request, db, code, latest(db, code))


def _content_of(
    request: Request, db: Session, code: str, row: TemplateVersion | None
) -> tuple[bytes, TemplateVersion | None]:
    if row is not None:
        return read_stored(request, db.get_one(StoredFile, row.file_id)), row
    if code not in BY_CODE:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return build(code), None


def to_pdf(request: Request, docx: bytes, provisional: bool) -> bytes:
    settings: Settings = request.app.state.settings
    pdf = convert(settings, docx, FileKind.DOCX)
    return watermark(pdf, WATERMARK) if provisional else pdf


def _template_out(request: Request, db: Session, code: str) -> TemplateOut:
    return _described(request, db, code, latest(db, code))


def _described(
    request: Request, db: Session, code: str, version: TemplateVersion | None
) -> TemplateOut:
    data, row = _content_of(request, db, code, version)
    fields, payslip = engine.read_fields(data)
    builtin = BY_CODE.get(code)
    return TemplateOut(
        code=code,
        name=row.name if row else BY_CODE[code].name,
        help=builtin.help if builtin else "Ajouté par votre équipe",
        version=row.version if row else 0,
        status=row.status if row else "provisional",
        payslip=payslip or code == PAYSLIP,
        source=builtin.source if builtin else None,
        fields=[FieldOut(name=f.name, label=f.label, kind=f.kind) for f in fields],
        updated_at=row.created_at if row else None,
    )


def _people(db: Session, at: datetime) -> list[PersonHint]:
    departments = {
        user: name
        for user, name in db.execute(
            select(FunctionAssignment.user_id, Department.name)
            .join(Department, Department.id == FunctionAssignment.department_id)
            .where(
                FunctionAssignment.started_at <= at,
                (FunctionAssignment.ended_at.is_(None)) | (FunctionAssignment.ended_at > at),
            )
        )
    }
    rows = db.execute(
        select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
        .join(User, User.id == PersonProfile.user_id)
        .where(User.status == "active")
        .order_by(PersonProfile.family_name, PersonProfile.given_name)
    )
    return [
        PersonHint(user_id=u, name=f"{given} {family}", department=departments.get(u))
        for u, given, family in rows
    ]


def _representative(db: Session, at: datetime) -> str | None:
    row = db.execute(
        select(PersonProfile.given_name, PersonProfile.family_name)
        .join(FunctionAssignment, FunctionAssignment.user_id == PersonProfile.user_id)
        .where(
            FunctionAssignment.function == "president",
            FunctionAssignment.started_at <= at,
            (FunctionAssignment.ended_at.is_(None)) | (FunctionAssignment.ended_at > at),
        )
        .limit(1)
    ).first()
    return f"{row[0]} {row[1]}" if row else None


@router.get("/templates", response_model=TemplateList)
def templates(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.TEMPLATES_USE)],
    db: DB,
) -> TemplateList:
    at = now(request)
    # La dernière version de chaque modèle, en une seule requête.
    versions = {
        row.code: row
        for row in db.scalars(
            select(TemplateVersion)
            .ext(distinct_on(TemplateVersion.code))
            .order_by(TemplateVersion.code, TemplateVersion.seq.desc())
        )
    }
    codes = [b.code for b in BUILTINS]
    codes += [c for c in versions if c not in BY_CODE]
    rights = effective_permissions(
        roles_of(db, session.user_id, at), session.amr, session.passkey_count
    )
    return TemplateList(
        templates=[_described(request, db, c, versions.get(c)) for c in codes],
        can_validate=Permission.TEMPLATES_VALIDATE in rights,
        company=current(request, db).company_name,
        representative=_representative(db, at),
        people=_people(db, at),
    )


@router.get("/templates/{code}/file", response_class=TemplateFileResponse)
def template_file(
    request: Request,
    code: str,
    _session: Annotated[CurrentSession, requires(Permission.TEMPLATES_USE)],
    db: DB,
) -> TemplateFileResponse:
    data, row = content(request, db, code)
    name = quote(f"{row.name if row else BY_CODE[code].name}.docx")
    return TemplateFileResponse(
        content=data,
        media_type=MEDIA_TYPES[FileKind.DOCX],
        headers={"content-disposition": f"attachment; filename*=UTF-8''{name}"},
    )


def _slug(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", ascii_name.lower()).strip("_")[:32] or "modele"


@router.post("/templates", response_model=TemplateOut, status_code=201)
def add_version(
    request: Request,
    body: TemplateIn,
    session: Annotated[CurrentSession, requires(Permission.TEMPLATES_USE, csrf=True)],
    db: DB,
) -> TemplateOut:
    at = now(request)
    stored, data = read_own_file(request, db, session.user_id, body.file_id)
    if stored.kind != FileKind.DOCX.value:
        raise _refused(422, "template_refused", "Un modèle est un fichier Word (.docx).")
    try:
        _, looped = engine.read_fields(data)
    except engine.TemplateRefusedError as exc:
        raise _refused(422, "template_refused", str(exc)) from exc
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('jini.templates', 0))"))
    code = body.code
    if code is None:
        code = base = _slug(body.name)
        suffix = 2
        while code in BY_CODE or latest(db, code) is not None:
            code, suffix = f"{base}_{suffix}", suffix + 1
    previous = latest(db, code)
    if body.code is not None and previous is None and code not in BY_CODE:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    payslip = previous.payslip if previous else code == PAYSLIP
    if payslip != looped:
        raise _refused(
            422,
            "template_refused",
            "Gardez la boucle des lignes dans la fiche de paie."
            if payslip
            else "La boucle des lignes est réservée à la fiche de paie.",
        )
    row = TemplateVersion(
        code=code,
        name=body.name.strip(),
        version=(previous.version if previous else 0) + 1,
        status="provisional",
        payslip=payslip,
        file_id=stored.id,
        rationale=body.rationale.strip(),
        created_by=session.user_id,
        created_at=at,
    )
    db.add(row)
    db.flush()
    _audit(request, db, "template.version_added", session.user_id, row, at)
    return _template_out(request, db, code)


@router.post("/templates/{code}/validate", response_model=TemplateOut)
def validate(
    request: Request,
    code: str,
    body: ValidateIn,
    session: Annotated[
        CurrentSession, requires(Permission.TEMPLATES_VALIDATE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> TemplateOut:
    """Valide la version que le Président a lue ; un modèle de départ devient sa version 1."""
    at = now(request)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('jini.templates', 0))"))
    data, version = content(request, db, code)
    if (version.version if version else 0) != body.version:
        raise _refused(409, "template_changed", "Une autre version est arrivée : relisez-la.")
    if version is not None and version.status == "validated":
        raise _refused(409, "template_already_validated", "Cette version est déjà validée.")
    file_id = version.file_id if version else _keep(request, db, code, data, session.user_id, at)
    row = TemplateVersion(
        code=code,
        name=version.name if version else BY_CODE[code].name,
        version=version.version if version else 1,
        status="validated",
        payslip=version.payslip if version else code == PAYSLIP,
        file_id=file_id,
        rationale=body.rationale.strip(),
        created_by=session.user_id,
        created_at=at,
    )
    db.add(row)
    db.flush()
    _audit(request, db, "template.validated", session.user_id, row, at)
    return _template_out(request, db, code)


def _keep(
    request: Request, db: Session, code: str, data: bytes, owner: uuid.UUID, at: datetime
) -> uuid.UUID:
    from jini.files.routes import _store

    key = f"templates/{at:%Y/%m}/{uuid.uuid4()}"
    _store(request).put(key, data, MEDIA_TYPES[FileKind.DOCX])
    row = StoredFile(
        storage_key=key,
        original_name=f"{BY_CODE[code].name}.docx",
        kind=FileKind.DOCX.value,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).digest(),
        uploaded_by=owner,
        uploaded_at=at,
    )
    db.add(row)
    db.flush()
    return row.id


def _audit(
    request: Request,
    db: Session,
    action: str,
    actor: uuid.UUID,
    row: TemplateVersion,
    at: datetime,
) -> None:
    record_event(
        db,
        category=Category.BUSINESS,
        action=action,
        actor_id=actor,
        resource_type="template",
        resource_id=row.id,
        occurred_at=at,
        after={"file_id": row.file_id, "version": row.version, "status": row.status},
        context=context(request),
    )


@router.post(
    "/templates/{code}/documents",
    response_model=FileOut,
    status_code=201,
    dependencies=[Depends(upload_rate_limit)],
)
def create_document(
    request: Request,
    code: str,
    body: DocumentIn,
    session: Annotated[CurrentSession, requires(Permission.TEMPLATES_USE, csrf=True)],
    db: DB,
) -> FileOut:
    at = now(request)
    data, _ = content(request, db, code)
    fields, looped = engine.read_fields(data)
    if looped or code == PAYSLIP:
        raise _refused(422, "template_payslip", "Les fiches de paie se créent dans « Paie ».")
    if set(body.values) - {f.name for f in fields}:
        raise _refused(422, "template_values", "Un champ n'appartient pas à ce modèle.")
    empty = next((f for f in fields if not body.values.get(f.name, "").strip()), None)
    if empty is not None:
        raise _refused(422, "template_values", f"À remplir : {empty.label}.")
    if any(len(v) > engine.MAX_VALUE for v in body.values.values()):
        raise _refused(422, "template_values", f"{engine.MAX_VALUE} caractères au plus par champ.")
    return _produce(request, db, session.user_id, code, body.title.strip(), body.values, at)


@router.post(
    "/templates/{code}/from-register",
    response_model=FileOut,
    status_code=201,
    dependencies=[Depends(upload_rate_limit)],
)
def create_from_register(
    request: Request,
    code: str,
    body: SourceIn,
    session: Annotated[CurrentSession, requires(Permission.TEMPLATES_USE, csrf=True)],
    db: DB,
) -> FileOut:
    """Acte rempli avec ce que le registre contient ; un champ inconnu reste « [à compléter] »."""
    at = now(request)
    builtin = BY_CODE.get(code)
    if builtin is None or builtin.source is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    read = (
        registers.transfer_values
        if builtin.source == "share_transfer"
        else registers.decision_values
    )
    found = read(db, current(request, db), body.source_id, at)
    if found is None:
        raise _refused(404, "source_not_found", "Inscription introuvable au registre.")
    about, values = found
    fields, _ = engine.read_fields(content(request, db, code)[0])
    known = {f.name: values.get(f.name, registers.MISSING) for f in fields}
    title = f"{builtin.name}, {about}"[:160]
    return _produce(request, db, session.user_id, code, title, known, at)


def _produce(
    request: Request,
    db: Session,
    author: uuid.UUID,
    code: str,
    title: str,
    values: dict[str, str],
    at: datetime,
) -> FileOut:
    data, row = content(request, db, code)
    provisional = row is None or row.status != "validated"
    docx = engine.fill(data, {k: v.strip() for k, v in values.items()})
    pdf = to_pdf(request, docx, provisional)
    stored = store_pdf(request, db, pdf, f"{title[:150]}.pdf", author, at)
    document = GeneratedDocument(
        template_code=code,
        template_version=row.version if row else 0,
        provisional=provisional,
        title=title,
        file_id=stored.id,
        created_by=author,
        created_at=at,
    )
    db.add(document)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="document.generated",
        actor_id=author,
        resource_type="generated_document",
        resource_id=document.id,
        occurred_at=at,
        after={"file_id": stored.id, "version": document.template_version},
        context=context(request),
    )
    return file_out(stored)
