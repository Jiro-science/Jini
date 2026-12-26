"""Signature électronique : routes (SPEC §6.H, lot 6).

Dans Jini (session) :
- `POST /api/signatures` : envoyer un PDF à signer (permission d'envoi ; le PDF est un fichier
  que l'émetteur a téléversé, figé par son empreinte) ;
- `GET /api/signatures` : ses demandes envoyées et celles à signer ;
- `POST /api/signatures/{id}/document` : lien temporaire vers le document (participants) ;
- `POST /api/signatures/{id}/sign` : signer, avec authentification récente et consentement ;
- `POST /api/signatures/{id}/decline`, `/cancel` : refuser (signataire), annuler (émetteur) ;
- `POST /api/signatures/{id}/result` : liens vers le document et le certificat scellés.
Signataires externes, par leur lien personnel (sans compte, limités en débit) :
- `GET /api/sign/{token}` : la demande telle qu'il peut la voir ; `GET .../document` : le PDF ;
- `POST /api/sign/{token}/code` : code à usage unique par mail ;
- `POST /api/sign/{token}/sign`, `/decline` : avec ce code et le consentement.
Vérification publique : `GET /api/verify/{code}`.
Un participant ne voit que ses demandes ; un inconnu reçoit 404. Chaque étape est en ajout seul,
auditée ; une signature est ancrée immédiatement.
"""

import hashlib
import hmac
import re
import secrets
import uuid
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.company_settings.service import current
from jini.config import Settings
from jini.db.session import db_session
from jini.entries import EntryModel
from jini.files.models import FileLink, StoredFile
from jini.files.routes import _store
from jini.http.file_response import VerifiedFileResponse
from jini.http.rate_limit import RateLimit
from jini.identity.models import User
from jini.identity.permissions import PUBLIC, Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.integrity.anchoring import request_anchor
from jini.mail import (
    DurationMinutes,
    ExternalSignatureCode,
    JiniPath,
    MailSendError,
    NotificationTitle,
    OneTimeCode,
)
from jini.organisation.models import PersonProfile
from jini.partners import service as partner_service
from jini.partners.models import Partner, PartnerSignature, PartnerStatusChange
from jini.policies import partners as partner_policy
from jini.policies import signatures as policy
from jini.signatures import service
from jini.signatures.models import (
    SignatureCode,
    SignatureCodeAttempt,
    SignatureEvent,
    SignatureField,
    SignatureRequest,
    SignatureResult,
    SignatureSigner,
)
from jini.signatures.seal import readable
from jini.signatures.stamp import Mark, page_count, stamp, watermark

router = APIRouter(tags=["signatures"])
DB = Annotated[Session, Depends(db_session, scope="function")]
NOT_FOUND = {"code": "signature_not_found", "message": "Demande introuvable."}
EMAIL = re.compile(
    r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}$"
)
HEX64 = re.compile(r"^[0-9a-f]{64}$")


async def _limit(request: Request, name: str, maximum: int, window: int) -> None:
    state = request.app.state
    limit: RateLimit | None = getattr(state, name, None)
    if limit is None:
        limit = RateLimit(maximum, window)
        setattr(state, name, limit)
    await limit(request)


async def external_rate_limit(request: Request) -> None:
    """Liens externes et vérification publique : 30 requêtes par minute et par adresse."""
    await _limit(request, "signature_rate_limit", 30, 60)


async def code_rate_limit(request: Request) -> None:
    """Envoi d'un code par mail : 5 par 10 minutes et par adresse."""
    await _limit(request, "signature_code_rate_limit", 5, 600)


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


# --- Modèles ---


class PlaceModel(BaseModel):
    """Où le champ est posé : page et rectangle en fractions de la page (haut à gauche)."""

    page: int = Field(ge=1, le=5000)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)


class FieldIn(BaseModel):
    label: str = Field(max_length=80)
    kind: str = Field(max_length=16)
    required: bool = True
    expected: str | None = Field(default=None, max_length=120)
    place: PlaceModel | None = None


class FieldOut(BaseModel):
    id: uuid.UUID
    label: str
    kind: str
    required: bool
    expected: str | None
    place: PlaceModel | None


class SignerIn(BaseModel):
    user_id: uuid.UUID | None = None
    email: str | None = Field(default=None, max_length=254)
    name: str | None = Field(default=None, max_length=160)
    # Champs que ce signataire remplira en signant (porteur, 18/11/2026).
    fields: list[FieldIn] = Field(default_factory=list, max_length=policy.MAX_FIELDS)


class SenderFieldIn(BaseModel):
    """Champ que l'émetteur remplit à l'envoi : sa valeur est gravée avant toute signature."""

    label: str = Field(max_length=80)
    kind: str = Field(max_length=16)
    value: str = Field(default="", max_length=policy.MAX_VALUE)
    expected: str | None = Field(default=None, max_length=120)
    place: PlaceModel


class RequestIn(EntryModel):
    title: str = Field(min_length=2, max_length=160)
    message: str | None = Field(default=None, max_length=2000)
    file_id: uuid.UUID
    sequential: bool = True
    expires_at: AwareDatetime
    signers: list[SignerIn] = Field(min_length=1, max_length=20)
    sender_fields: list[SenderFieldIn] = Field(default_factory=list, max_length=policy.MAX_FIELDS)
    # Partenariat à signer (§6.I) : la fiche passe à « signé » à la fin du scellement.
    partner_id: uuid.UUID | None = None


class SignerOut(BaseModel):
    name: str
    external: bool
    status: str
    signed_at: datetime | None


class RequestOut(BaseModel):
    id: uuid.UUID
    title: str
    message: str | None
    status: str
    sealed: bool
    sender: str
    created_at: datetime
    expires_at: datetime
    sequential: bool
    document_sha256: str
    signers: list[SignerOut]
    # Pour la personne qui lit : son statut de signataire, et ce qu'elle peut faire.
    my_status: str | None
    my_fields: list[FieldOut]
    can_sign: bool
    can_cancel: bool
    consent: str
    verification_code: str | None


class RequestList(BaseModel):
    sent: list[RequestOut]
    to_sign: list[RequestOut]
    can_send: bool


class ReasonIn(EntryModel):
    reason: str = Field(min_length=3, max_length=500)


class SignIn(BaseModel):
    consent: Literal[True]
    document_sha256: str = Field(max_length=64)
    values: dict[str, str] = Field(default_factory=dict, max_length=policy.MAX_FIELDS)


class LinkOut(BaseModel):
    url: str
    expires_at: datetime


class ResultOut(BaseModel):
    document_url: str
    certificate_url: str
    expires_at: datetime


class ExternalOut(BaseModel):
    title: str
    message: str | None
    sender: str
    signer: str
    status: str
    my_status: str
    document_sha256: str
    consent: str
    fields: list[FieldOut]


class ExternalSignIn(BaseModel):
    code: str = Field(max_length=6)
    consent: Literal[True]
    document_sha256: str = Field(max_length=64)
    values: dict[str, str] = Field(default_factory=dict, max_length=policy.MAX_FIELDS)


class ExternalDeclineIn(EntryModel):
    code: str = Field(max_length=6)
    reason: str = Field(min_length=3, max_length=500)


class Done(BaseModel):
    status: str


class VerifyOut(BaseModel):
    title: str
    status: str
    sealed: bool
    signed_document_sha256: str | None
    signers: list[SignerOut]


# --- Outils ---


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(
                PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name
            ).where(PersonProfile.user_id.in_(ids))
        )
    }


def _signer_out(
    state: service.State, signer: SignatureSigner, names: dict[uuid.UUID, str], at: datetime
) -> SignerOut:
    plan = state.signer_policy(signer.id)
    return SignerOut(
        name=names.get(signer.user_id, signer.name) if signer.user_id else signer.name,
        external=signer.email is not None,
        status=policy.signer_status(state.plan, plan, at).value,
        signed_at=plan.signed_at,
    )


def _fields_out(fields: list[SignatureField]) -> list[FieldOut]:
    return [
        FieldOut(
            id=f.id,
            label=f.label,
            kind=f.kind,
            required=f.required,
            expected=f.expected,
            place=PlaceModel(**asdict(place)) if (place := service.place_of(f)) else None,
        )
        for f in fields
    ]


def _out(db: Session, state: service.State, viewer: uuid.UUID | None, at: datetime) -> RequestOut:
    row = state.row
    names = _names(db, {s.user_id for s in state.signers if s.user_id} | {row.created_by})
    mine = next((s for s in state.signers if viewer and s.user_id == viewer), None)
    status = policy.status(state.plan, at)
    sealed = any(e.kind == "sealed" for e in state.events)
    return RequestOut(
        id=row.id,
        title=row.title,
        message=row.message,
        status=status.value,
        sealed=sealed,
        sender=names.get(row.created_by, ""),
        created_at=row.created_at,
        expires_at=row.expires_at,
        sequential=row.sequential,
        document_sha256=row.document_sha256.hex(),
        signers=[_signer_out(state, s, names, at) for s in state.signers],
        my_status=policy.signer_status(state.plan, state.signer_policy(mine.id), at).value
        if mine
        else None,
        my_fields=_fields_out(service.fields_of(db, [mine.id])[mine.id]) if mine else [],
        can_sign=bool(mine) and policy.may_act(state.plan, mine.id, at).allowed if mine else False,
        can_cancel=viewer is not None
        and policy.may_cancel(state.plan, row.created_by, viewer, at).allowed,
        consent=policy.consent(row.document_sha256.hex()),
        verification_code=row.verification_code if sealed else None,
    )


def _participant(db: Session, request_id: uuid.UUID, user_id: uuid.UUID) -> SignatureRequest:
    row = db.get(SignatureRequest, request_id)
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    involved = row.created_by == user_id or db.scalar(
        select(SignatureSigner.id).where(
            SignatureSigner.request_id == row.id, SignatureSigner.user_id == user_id
        )
    )
    if not involved:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row


def _signature_file_of(db: Session, file_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    """Le fichier est le document d'une demande, son résultat scellé ou sa preuve, et la
    personne y est partie (auteur ou signataire), aujourd'hui encore."""
    requests = set(
        db.scalars(select(SignatureRequest.id).where(SignatureRequest.file_id == file_id))
    )
    requests |= set(
        db.scalars(
            select(SignatureResult.request_id).where(
                (SignatureResult.file_id == file_id)
                | (SignatureResult.certificate_file_id == file_id)
            )
        )
    )
    for request_id in requests:
        row = db.get(SignatureRequest, request_id)
        if row is None:
            continue
        if row.created_by == user_id or db.scalar(
            select(SignatureSigner.id).where(
                SignatureSigner.request_id == row.id, SignatureSigner.user_id == user_id
            )
        ):
            return True
    return False


def _lock(db: Session, request_id: uuid.UUID) -> None:
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"jini.signature.{request_id}"},
    )


def _event(
    db: Session,
    request: Request,
    row: SignatureRequest,
    kind: str,
    at: datetime,
    *,
    signer: SignatureSigner | None = None,
    actor: uuid.UUID | None = None,
    reason: str | None = None,
    method: str | None = None,
) -> SignatureEvent:
    event = SignatureEvent(
        request_id=row.id,
        signer_id=signer.id if signer else None,
        kind=kind,
        reason=reason,
        method=method,
        occurred_at=at,
    )
    if kind == "signed":
        event.consent_sha256 = hashlib.sha256(
            policy.consent(row.document_sha256.hex()).encode()
        ).digest()
        event.document_sha256 = row.document_sha256
    db.add(event)
    db.flush()
    record_event(
        db,
        category=Category.SECURITY if kind == "signed" else Category.BUSINESS,
        action=f"signature.{kind}",
        actor_id=actor,
        resource_type="signature_request",
        resource_id=row.id,
        occurred_at=at,
        after={"signer_id": signer.id if signer else None, "method": method},
        rationale=reason,
        context=service.context(request),
    )
    return event


def _after_signature(request: Request, db: Session, row: SignatureRequest, at: datetime) -> str:
    """Après une signature : ancrage immédiat, signataire suivant, ou clôture et scellement."""
    request_anchor(db, "signature.signed", at)
    state = service.state_of(db, row)
    status = policy.status(state.plan, at)
    if status is policy.RequestStatus.COMPLETED:
        _event(db, request, row, "completed", at)
        notify_sender(request, db, row, NotificationTitle.SIGNATURE_COMPLETED)
        service.finalize(request, db, service.state_of(db, row), at)
    else:
        service.notify_next(request, db, state, at)
    return status.value


def notify_sender(
    request: Request, db: Session, row: SignatureRequest, title: NotificationTitle
) -> None:
    from jini.capital.notify import notify

    notify(db, request.app.state.mail_sender, {row.created_by}, title, path=service.SIGNATURES_PATH)


def _store_values(
    db: Session, signer: SignatureSigner, values: dict[str, str], at: datetime
) -> None:
    """Valeurs des champs du signataire, vérifiées puis enregistrées avec sa signature."""
    fields = service.as_policy_fields(service.fields_of(db, [signer.id])[signer.id])
    checked, problem = policy.check_values(fields, values, declared_name=signer.user_id is None)
    if problem:
        raise _refused(422, "signature_values_invalid", problem)
    name, email = service.identity_of(db, signer)
    # Le nom déclaré par un extérieur l'emporte sur celui saisi par l'émetteur.
    checked = policy.auto_values(fields, name, email, service.today(at)) | checked
    service.store_values(db, checked, at)


def _check_places(pdf: bytes, places: list[PlaceModel]) -> None:
    """Chaque champ tient sur une page qui existe, et le document accepte la gravure : mieux vaut
    un refus à l'envoi qu'après toutes les signatures."""
    if not places:
        return
    try:
        pages = page_count(pdf)
        chosen = [policy.Place(**p.model_dump()) for p in places]
        problem = next((p for p in (policy.valid_place(c, pages) for c in chosen) if p), None)
        if problem is None:
            stamp(pdf, [Mark(c, "text", "essai") for c in chosen])
    except Exception as exc:
        raise _refused(
            422, "signature_pdf_unreadable", "Ce PDF n'accepte pas de champs posés dessus."
        ) from exc
    if problem:
        raise _refused(422, "signature_field_invalid", problem)


def _fill_as_sender(
    request: Request,
    db: Session,
    sender: uuid.UUID,
    stored: StoredFile,
    data: bytes,
    items: list[SenderFieldIn],
    at: datetime,
) -> StoredFile:
    """Grave les valeurs de l'émetteur et garde ce nouveau PDF : c'est lui que chacun signe."""
    fields = [
        policy.Field(uuid.uuid4(), i.label.strip(), i.kind, i.kind != "checkbox", i.expected)
        for i in items
    ]
    for item in items:
        problem = policy.valid_field(item.label, item.kind, item.expected)
        if problem is None and item.kind == "signature":
            problem = "Pour signer aussi, ajoutez-vous aux signataires"
        if problem:
            raise _refused(422, "signature_field_invalid", problem)
    values = {
        str(f.id): i.value
        for f, i in zip(fields, items, strict=True)
        if f.kind not in policy.AUTO_KINDS
    }
    checked, problem = policy.check_values(fields, values)
    if problem:
        raise _refused(422, "signature_values_invalid", problem)
    name, email = service.profile_identity(db, sender)
    checked |= policy.auto_values(fields, name, email, service.today(at))
    marks = [
        service.mark(policy.Place(**item.place.model_dump()), field.kind, checked[field.id])
        for field, item in zip(fields, items, strict=True)
        if field.id in checked
    ]
    filled = service.store_pdf(request, db, stamp(data, marks), stored.original_name, sender, at)
    record_event(
        db,
        category=Category.BUSINESS,
        action="document.filled_by_sender",
        actor_id=sender,
        resource_type="file",
        resource_id=filled.id,
        occurred_at=at,
        after={"source_file_id": stored.id, "fields": len(fields)},
        context=service.context(request),
    )
    return filled


def _partner_to_sign(
    db: Session, user_id: uuid.UUID, partner_id: uuid.UUID | None, at: datetime
) -> Partner | None:
    """Le référent envoie à la signature un partenariat en discussion ou prêt à signer ;
    une fiche invisible reste introuvable."""
    if partner_id is None:
        return None
    partner = db.get(Partner, partner_id)
    me = partner_service.member(db, user_id, at)
    current = partner_service.as_policy(db, partner) if partner is not None else None
    if partner is None or current is None or not partner_policy.may_see(me, current):
        raise _refused(404, "partner_not_found", "Partenaire introuvable.")
    decision = partner_policy.may_send_for_signature(me, current)
    if not decision.allowed:
        raise _refused(403, "partner_signature_refused", decision.reason or "Refusé.")
    return partner


def _link_partner(
    request: Request,
    db: Session,
    partner: Partner,
    row: SignatureRequest,
    user_id: uuid.UUID,
    at: datetime,
) -> None:
    db.add(PartnerSignature(request_id=row.id, partner_id=partner.id, linked_at=at))
    if partner_service.statuses(db, [partner.id]).get(partner.id) != "to_sign":
        db.add(
            PartnerStatusChange(
                partner_id=partner.id,
                status="to_sign",
                reason="Envoyé à la signature",
                actor_id=user_id,
                changed_at=at,
            )
        )
    record_event(
        db,
        category=Category.BUSINESS,
        action="partner.sent_for_signature",
        actor_id=user_id,
        resource_type="partner",
        resource_id=partner.id,
        occurred_at=at,
        after={"signature_request_id": row.id},
        context=service.context(request),
    )


def _digest_matches(given: str, row: SignatureRequest) -> bool:
    return bool(HEX64.match(given)) and hmac.compare_digest(given, row.document_sha256.hex())


# --- Dans Jini ---


@router.post("/signatures", response_model=RequestOut, status_code=201)
def send_request(
    request: Request,
    body: RequestIn,
    session: Annotated[CurrentSession, requires(Permission.SIGNATURES_SEND, csrf=True)],
    db: DB,
) -> RequestOut:
    at = now(request)
    max_days = int(current(request, db).signature_max_days)
    pairs = [(s.user_id, s.email) for s in body.signers]
    problem = policy.valid_setup(pairs, session.user_id, at, body.expires_at, max_days)
    if problem:
        raise _refused(422, "signature_setup_invalid", problem)
    partner = _partner_to_sign(db, session.user_id, body.partner_id, at)
    stored = db.get(StoredFile, body.file_id)
    if stored is None or stored.uploaded_by != session.user_id:
        raise _refused(404, "file_not_found", "Fichier introuvable.")
    if stored.kind != "pdf":
        raise _refused(422, "signature_pdf_required", "Seul un PDF se signe.")
    data = _store(request).get(stored.storage_key)
    if hashlib.sha256(data).digest() != stored.sha256 or not readable(data):
        raise _refused(422, "signature_pdf_unreadable", "Ce PDF ne peut pas être signé.")
    names = _names(db, {s.user_id for s in body.signers if s.user_id})
    for item in body.signers:
        if item.user_id is not None:
            user = db.get(User, item.user_id)
            if user is None or user.status != "active":
                raise _refused(422, "signer_not_found", "Signataire introuvable ou inactif.")
        elif not (item.email and EMAIL.match(item.email.strip()) and (item.name or "").strip()):
            raise _refused(422, "signer_invalid", "Un externe a une adresse valide et un nom.")
        for field in item.fields:
            problem = policy.valid_field(field.label, field.kind, field.expected)
            if problem:
                raise _refused(422, "signature_field_invalid", problem)
    places = [f.place for s in body.signers for f in s.fields if f.place]
    _check_places(data, places + [f.place for f in body.sender_fields])
    if body.sender_fields:
        stored = _fill_as_sender(request, db, session.user_id, stored, data, body.sender_fields, at)
    row = SignatureRequest(
        title=body.title.strip(),
        message=(body.message or "").strip() or None,
        file_id=stored.id,
        document_sha256=stored.sha256,
        sequential=body.sequential,
        expires_at=body.expires_at,
        verification_code=service.verification_code(),
        created_by=session.user_id,
        created_at=at,
    )
    db.add(row)
    db.flush()
    invitations: list[tuple[str, str]] = []
    for position, item in enumerate(body.signers, start=1):
        if item.user_id is not None:
            signer = SignatureSigner(
                request_id=row.id,
                position=position,
                user_id=item.user_id,
                name=names.get(item.user_id, ""),
            )
        else:
            token = secrets.token_urlsafe(32)
            email = (item.email or "").strip().lower()
            signer = SignatureSigner(
                request_id=row.id,
                position=position,
                email=email,
                name=(item.name or "").strip(),
                token_hash=service.token_hash(token),
            )
            invitations.append((email, token))
        db.add(signer)
        db.flush()
        for index, field in enumerate(item.fields, start=1):
            db.add(
                SignatureField(
                    signer_id=signer.id,
                    position=index,
                    label=field.label.strip(),
                    kind=field.kind,
                    required=field.required,
                    expected=(field.expected or "").strip() or None,
                    **(field.place.model_dump() if field.place else {}),
                )
            )
    db.flush()
    _event(db, request, row, "sent", at, actor=session.user_id)
    if partner is not None:
        _link_partner(request, db, partner, row, session.user_id, at)
    state = service.state_of(db, row)
    service.notify_next(request, db, state, at)
    for email, token in invitations:
        service.invite_external(request, email, token)
    return _out(db, state, session.user_id, at)


@router.get("/signatures", response_model=RequestList)
def my_requests(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.SIGNATURES_USE)],
    db: DB,
) -> RequestList:
    at = now(request)
    rows = db.scalars(
        select(SignatureRequest)
        .where(
            or_(
                SignatureRequest.created_by == session.user_id,
                SignatureRequest.id.in_(
                    select(SignatureSigner.request_id).where(
                        SignatureSigner.user_id == session.user_id
                    )
                ),
            )
        )
        .order_by(SignatureRequest.created_at.desc())
        .limit(200)
    )
    sent: list[RequestOut] = []
    to_sign: list[RequestOut] = []
    for row in rows:
        out = _out(db, service.state_of(db, row), session.user_id, at)
        (sent if row.created_by == session.user_id else to_sign).append(out)
        if row.created_by == session.user_id and out.my_status is not None:
            to_sign.append(out)
    roles = roles_of(db, session.user_id, at)
    can_send = Permission.SIGNATURES_SEND in effective_permissions(
        roles, session.amr, session.passkey_count
    )
    return RequestList(sent=sent, to_sign=to_sign, can_send=can_send)


def _file_link(
    db: Session, request: Request, file_id: uuid.UUID, user_id: uuid.UUID, at: datetime
) -> tuple[str, datetime]:
    settings: Settings = request.app.state.settings
    token = secrets.token_urlsafe(32)
    expires = at + timedelta(seconds=settings.file_link_seconds)
    db.add(
        FileLink(
            token_hash=service.token_hash(token),
            file_id=file_id,
            user_id=user_id,
            created_at=at,
            expires_at=expires,
        )
    )
    return f"/api/signatures/download/{token}", expires


@router.post("/signatures/{request_id}/document", response_model=LinkOut)
def document_link(
    request: Request,
    request_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.SIGNATURES_USE, csrf=True)],
    db: DB,
) -> LinkOut:
    at = now(request)
    row = _participant(db, request_id, session.user_id)
    signer = db.scalar(
        select(SignatureSigner).where(
            SignatureSigner.request_id == row.id, SignatureSigner.user_id == session.user_id
        )
    )
    if signer is not None:
        _event(db, request, row, "viewed", at, signer=signer, actor=session.user_id)
    url, expires = _file_link(db, request, row.file_id, session.user_id, at)
    if signer is not None and _signed_and_waiting(service.state_of(db, row), signer, at):
        url = f"/api/signatures/{row.id}/download/{url.rsplit('/', 1)[-1]}"
    return LinkOut(url=url, expires_at=expires)


def _signed_and_waiting(state: service.State, signer: SignatureSigner, at: datetime) -> bool:
    """La personne a signé, d'autres pas encore : le document scellé n'existe pas."""
    return (
        policy.status(state.plan, at) is policy.RequestStatus.IN_PROGRESS
        and state.signer_policy(signer.id).signed_at is not None
    )


@router.post("/signatures/{request_id}/result", response_model=ResultOut)
def result_links(
    request: Request,
    request_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.SIGNATURES_USE, csrf=True)],
    db: DB,
) -> ResultOut:
    at = now(request)
    row = _participant(db, request_id, session.user_id)
    result = db.scalar(select(SignatureResult).where(SignatureResult.request_id == row.id))
    if result is None:
        raise _refused(409, "signature_not_sealed", "Document pas encore scellé.")
    doc_url, expires = _file_link(db, request, result.file_id, session.user_id, at)
    proof_url, _ = _file_link(db, request, result.certificate_file_id, session.user_id, at)
    return ResultOut(document_url=doc_url, certificate_url=proof_url, expires_at=expires)


def _take_link(
    request: Request, db: Session, token: str, user_id: uuid.UUID, at: datetime
) -> tuple[StoredFile, bytes]:
    """Le fichier d'un lien, vérifié ; le lien ne sert qu'une fois, et qu'à sa personne."""
    link = db.execute(
        select(FileLink).where(FileLink.token_hash == service.token_hash(token)).with_for_update()
    ).scalar_one_or_none()
    if link is None or link.user_id != user_id or link.used_at is not None or at >= link.expires_at:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    stored = db.get(StoredFile, link.file_id)
    if (
        stored is None
        or stored.kind != "pdf"
        or not _signature_file_of(db, stored.id, link.user_id)
    ):
        # Seuls les documents et preuves d'une demande où la personne est partie (audit F1) :
        # un lien émis par un autre module n'ouvre rien ici.
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    link.used_at = at
    data = _store(request).get(stored.storage_key)
    if hashlib.sha256(data).digest() != stored.sha256:
        raise _refused(409, "file_integrity_error", "Fichier indisponible.")
    record_event(
        db,
        category=Category.SECURITY,
        action="file.downloaded",
        actor_id=user_id,
        resource_type="file",
        resource_id=stored.id,
        occurred_at=at,
    )
    return stored, data


@router.get("/signatures/download/{token}", response_class=VerifiedFileResponse)
def download(
    request: Request,
    token: str,
    session: Annotated[CurrentSession, requires(Permission.SIGNATURES_USE)],
    db: DB,
) -> VerifiedFileResponse:
    stored, data = _take_link(request, db, token, session.user_id, now(request))
    return VerifiedFileResponse(
        content=data,
        media_type="application/pdf",
        headers={"content-disposition": f"inline; filename*=UTF-8''{quote(stored.original_name)}"},
    )


@router.get("/signatures/{request_id}/download/{token}", response_class=VerifiedFileResponse)
def waiting_copy(
    request: Request,
    request_id: uuid.UUID,
    token: str,
    session: Annotated[CurrentSession, requires(Permission.SIGNATURES_USE)],
    db: DB,
) -> VerifiedFileResponse:
    """Après sa signature, en attendant les autres : le document avec ce que la personne y a mis,
    et rien de ce qu'ont saisi les autres. « EN ATTENTE » en travers : seul le document scellé
    fait foi. Rien n'est gardé."""
    at = now(request)
    row = _participant(db, request_id, session.user_id)
    state = service.state_of(db, row)
    signer = next((s for s in state.signers if s.user_id == session.user_id), None)
    if signer is None or not _signed_and_waiting(state, signer, at):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    stored, data = _take_link(request, db, token, session.user_id, at)
    if stored.id != row.file_id:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    copy = watermark(stamp(data, service.marks(db, state, only=signer.id)), "EN ATTENTE")
    return VerifiedFileResponse(
        content=copy,
        media_type="application/pdf",
        headers={
            "content-disposition": "inline; filename*=UTF-8''"
            + quote(f"{row.title[:100]} (en attente).pdf")
        },
    )


@router.post("/signatures/{request_id}/sign", response_model=Done)
def sign(
    request: Request,
    request_id: uuid.UUID,
    body: SignIn,
    session: Annotated[
        CurrentSession, requires(Permission.SIGNATURES_USE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> Done:
    at = now(request)
    _lock(db, request_id)
    row = _participant(db, request_id, session.user_id)
    state = service.state_of(db, row)
    signer = next((s for s in state.signers if s.user_id == session.user_id), None)
    decision = policy.may_act(state.plan, signer.id, at) if signer else None
    if signer is None or decision is None or not decision.allowed:
        reason = decision.reason if decision and decision.reason else "Refusé."
        raise _refused(403, "signature_refused", reason)
    if not _digest_matches(body.document_sha256, row):
        raise _refused(409, "signature_document_changed", "Le document n'est plus le même.")
    _store_values(db, signer, body.values, at)
    _event(
        db,
        request,
        row,
        "signed",
        at,
        signer=signer,
        actor=session.user_id,
        method="reauthentication",
    )
    return Done(status=_after_signature(request, db, row, at))


@router.post("/signatures/{request_id}/decline", response_model=Done)
def decline(
    request: Request,
    request_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[CurrentSession, requires(Permission.SIGNATURES_USE, csrf=True)],
    db: DB,
) -> Done:
    at = now(request)
    _lock(db, request_id)
    row = _participant(db, request_id, session.user_id)
    state = service.state_of(db, row)
    signer = next((s for s in state.signers if s.user_id == session.user_id), None)
    if signer is None or not policy.may_act(state.plan, signer.id, at).allowed:
        raise _refused(403, "signature_refused", "Refus impossible.")
    _event(
        db,
        request,
        row,
        "declined",
        at,
        signer=signer,
        actor=session.user_id,
        reason=body.reason.strip(),
    )
    notify_sender(request, db, row, NotificationTitle.SIGNATURE_DECLINED)
    return Done(status=policy.RequestStatus.DECLINED.value)


@router.post("/signatures/{request_id}/cancel", response_model=Done)
def cancel(
    request: Request,
    request_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[CurrentSession, requires(Permission.SIGNATURES_USE, csrf=True)],
    db: DB,
) -> Done:
    at = now(request)
    _lock(db, request_id)
    row = _participant(db, request_id, session.user_id)
    state = service.state_of(db, row)
    decision = policy.may_cancel(state.plan, row.created_by, session.user_id, at)
    if not decision.allowed:
        raise _refused(403, "signature_cancel_refused", decision.reason or "Refusé.")
    _event(db, request, row, "cancelled", at, actor=session.user_id, reason=body.reason.strip())
    return Done(status=policy.RequestStatus.CANCELLED.value)


# --- Signataires externes (lien personnel, sans compte) ---


def _external(db: Session, token: str) -> tuple[SignatureRequest, SignatureSigner]:
    signer = db.scalar(
        select(SignatureSigner).where(SignatureSigner.token_hash == service.token_hash(token))
    )
    row = db.get(SignatureRequest, signer.request_id) if signer else None
    if signer is None or row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row, signer


@router.get(
    "/sign/{token}",
    response_model=ExternalOut,
    dependencies=[PUBLIC, Depends(external_rate_limit)],
)
def external_view(request: Request, token: str, db: DB) -> ExternalOut:
    at = now(request)
    row, signer = _external(db, token)
    state = service.state_of(db, row)
    names = _names(db, {row.created_by})
    return ExternalOut(
        title=row.title,
        message=row.message,
        sender=names.get(row.created_by, ""),
        signer=signer.name,
        status=policy.status(state.plan, at).value,
        my_status=policy.signer_status(state.plan, state.signer_policy(signer.id), at).value,
        document_sha256=row.document_sha256.hex(),
        consent=policy.consent(row.document_sha256.hex()),
        fields=_fields_out(service.fields_of(db, [signer.id])[signer.id]),
    )


@router.get(
    "/sign/{token}/document",
    response_class=VerifiedFileResponse,
    dependencies=[PUBLIC, Depends(external_rate_limit)],
)
def external_document(request: Request, token: str, db: DB) -> VerifiedFileResponse:
    at = now(request)
    row, signer = _external(db, token)
    stored = db.get(StoredFile, row.file_id)
    if stored is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    data = _store(request).get(stored.storage_key)
    if hashlib.sha256(data).digest() != row.document_sha256:
        raise _refused(409, "file_integrity_error", "Fichier indisponible.")
    _event(db, request, row, "viewed", at, signer=signer)
    return VerifiedFileResponse(
        content=data,
        media_type="application/pdf",
        headers={"content-disposition": f"inline; filename*=UTF-8''{quote(stored.original_name)}"},
    )


@router.post(
    "/sign/{token}/code",
    response_model=Done,
    dependencies=[PUBLIC, Depends(code_rate_limit)],
)
def external_code(request: Request, token: str, db: DB) -> Done:
    at = now(request)
    row, signer = _external(db, token)
    _lock(db, row.id)
    state = service.state_of(db, row)
    if not policy.may_act(state.plan, signer.id, at).allowed or signer.email is None:
        raise _refused(409, "signature_not_your_turn", "Signature impossible pour l'instant.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(SignatureCode(signer_id=signer.id, code_hash=_code_hash(signer, code), issued_at=at))
    _event(db, request, row, "code_sent", at, signer=signer)
    minutes = int(current(request, db).signature_otp_minutes)
    try:
        request.app.state.mail_sender.send(
            (signer.email,),
            ExternalSignatureCode(
                OneTimeCode(code), DurationMinutes(minutes), JiniPath(f"/signer/{token}")
            ),
        )
    except MailSendError:
        raise _refused(503, "mail_unavailable", "Le code n'a pas pu être envoyé.") from None
    return Done(status="code_sent")


def _code_hash(signer: SignatureSigner, code: str) -> bytes:
    # Lié au signataire : un code ne vaut que pour lui.
    return hashlib.sha256(f"{signer.id}:{code}".encode()).digest()


def _check_code(
    request: Request, db: Session, signer: SignatureSigner, code: str, at: datetime
) -> None:
    settings = current(request, db)
    latest = db.scalar(
        select(SignatureCode)
        .where(SignatureCode.signer_id == signer.id)
        .order_by(SignatureCode.issued_at.desc())
        .limit(1)
    )
    if latest is None:
        raise _refused(403, "signature_code_invalid", "Code invalide ou expiré.")
    attempts = list(
        db.scalars(select(SignatureCodeAttempt).where(SignatureCodeAttempt.code_id == latest.id))
    )
    usable = policy.otp_usable(
        latest.issued_at,
        len(attempts),
        any(a.success for a in attempts),
        at,
        int(settings.signature_otp_attempts),
        timedelta(minutes=int(settings.signature_otp_minutes)),
    )
    ok = (
        usable
        and bool(re.fullmatch(r"[0-9]{6}", code))
        and hmac.compare_digest(_code_hash(signer, code), latest.code_hash)
    )
    db.add(SignatureCodeAttempt(code_id=latest.id, success=ok, attempted_at=at))
    db.flush()
    if not ok:
        # L'essai raté est enregistré même si la requête échoue ensuite.
        db.commit()
        raise _refused(403, "signature_code_invalid", "Code invalide ou expiré.")


@router.post(
    "/sign/{token}/sign",
    response_model=Done,
    dependencies=[PUBLIC, Depends(external_rate_limit)],
)
def external_sign(request: Request, token: str, body: ExternalSignIn, db: DB) -> Done:
    at = now(request)
    row, signer = _external(db, token)
    _lock(db, row.id)
    state = service.state_of(db, row)
    if not policy.may_act(state.plan, signer.id, at).allowed:
        raise _refused(409, "signature_not_your_turn", "Signature impossible pour l'instant.")
    if not _digest_matches(body.document_sha256, row):
        raise _refused(409, "signature_document_changed", "Le document n'est plus le même.")
    fields = service.as_policy_fields(service.fields_of(db, [signer.id])[signer.id])
    _, problem = policy.check_values(fields, body.values)
    if problem:
        raise _refused(422, "signature_values_invalid", problem)
    _check_code(request, db, signer, body.code, at)
    _store_values(db, signer, body.values, at)
    _event(db, request, row, "signed", at, signer=signer, method="email_code")
    return Done(status=_after_signature(request, db, row, at))


@router.post(
    "/sign/{token}/decline",
    response_model=Done,
    dependencies=[PUBLIC, Depends(external_rate_limit)],
)
def external_decline(request: Request, token: str, body: ExternalDeclineIn, db: DB) -> Done:
    at = now(request)
    row, signer = _external(db, token)
    _lock(db, row.id)
    state = service.state_of(db, row)
    if not policy.may_act(state.plan, signer.id, at).allowed:
        raise _refused(409, "signature_not_your_turn", "Refus impossible pour l'instant.")
    _check_code(request, db, signer, body.code, at)
    _event(db, request, row, "declined", at, signer=signer, reason=body.reason.strip())
    notify_sender(request, db, row, NotificationTitle.SIGNATURE_DECLINED)
    return Done(status=policy.RequestStatus.DECLINED.value)


# --- Vérification publique ---


@router.get(
    "/verify/{code}",
    response_model=VerifyOut,
    dependencies=[PUBLIC, Depends(external_rate_limit)],
)
def verify(request: Request, code: str, db: DB) -> VerifyOut:
    at = now(request)
    row = db.scalar(
        select(SignatureRequest).where(SignatureRequest.verification_code == code.strip().upper())
    )
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    state = service.state_of(db, row)
    result = db.scalar(select(SignatureResult).where(SignatureResult.request_id == row.id))
    names = _names(db, {s.user_id for s in state.signers if s.user_id})
    return VerifyOut(
        title=row.title,
        status=policy.status(state.plan, at).value,
        sealed=result is not None,
        signed_document_sha256=result.sha256.hex() if result else None,
        signers=[_signer_out(state, s, names, at) for s in state.signers],
    )
