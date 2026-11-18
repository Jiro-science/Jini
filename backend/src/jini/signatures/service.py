"""Signature : état d'une demande, envoi aux signataires, clôture (certificat, scellement, copies).

Tout se lit sur les événements en ajout seul ; rien ne se met à jour. La clôture (tous ont signé)
produit, dans la même transaction : le certificat de preuve, le document et le certificat scellés
(PAdES, horodatage RFC 3161 si réglé), l'événement « sealed », puis une copie à chaque signataire.
Un échec de scellement (certificat absent sur un serveur, autorité injoignable) n'annule jamais
les signatures : la demande reste « terminée, à sceller » et une alerte est journalisée.
"""

import hashlib
import json
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.notify import notify
from jini.config import Settings
from jini.files.models import StoredFile
from jini.files.routes import _store
from jini.integrity.anchoring import request_anchor
from jini.mail import (
    Attachment,
    AttachmentType,
    JiniPath,
    MailSendError,
    NotificationAction,
    NotificationTitle,
    SignedDocumentCopy,
    VerificationCode,
)
from jini.organisation.models import PersonProfile
from jini.policies import signatures as policy
from jini.signatures import certificate
from jini.signatures.models import (
    SignatureDrawing,
    SignatureEvent,
    SignatureField,
    SignatureFieldValue,
    SignaturePlacement,
    SignatureRequest,
    SignatureResult,
    SignatureSigner,
)
from jini.signatures.seal import SealUnavailableError, seal

logger = logging.getLogger("jini.signatures")
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
SIGNATURES_PATH = JiniPath("/signatures")
METHODS = {"reauthentication": "authentification renforcée Jini", "email_code": "code par mail"}


def verification_code() -> str:
    raw = "".join(secrets.choice(CROCKFORD) for _ in range(16))
    return "-".join(raw[i : i + 4] for i in range(0, 16, 4))


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


@dataclass(frozen=True)
class State:
    row: SignatureRequest
    signers: list[SignatureSigner]
    events: list[SignatureEvent]
    plan: policy.Request

    def signer_policy(self, signer_id: uuid.UUID) -> policy.Signer:
        return next(s for s in self.plan.signers if s.id == signer_id)


def state_of(db: Session, row: SignatureRequest) -> State:
    signers = list(
        db.scalars(
            select(SignatureSigner)
            .where(SignatureSigner.request_id == row.id)
            .order_by(SignatureSigner.position)
        )
    )
    events = list(
        db.scalars(
            select(SignatureEvent)
            .where(SignatureEvent.request_id == row.id)
            .order_by(SignatureEvent.seq)
        )
    )
    signed = {e.signer_id: e.occurred_at for e in events if e.kind == "signed"}
    declined = {e.signer_id: e.occurred_at for e in events if e.kind == "declined"}
    cancelled = next((e.occurred_at for e in events if e.kind == "cancelled"), None)
    return State(
        row,
        signers,
        events,
        policy.Request(
            row.sequential,
            tuple(
                policy.Signer(s.id, s.position, signed.get(s.id), declined.get(s.id))
                for s in signers
            ),
            row.expires_at,
            cancelled,
        ),
    )


def context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def notify_next(request: Request, db: Session, state: State, now: datetime) -> None:
    """Prévient chaque signataire interne dont c'est le tour (lien seulement, jamais le document).
    Un externe reçoit son lien personnel à la création ; sa page lui dit si c'est son tour."""
    sender = request.app.state.mail_sender
    for signer in state.signers:
        current = policy.signer_status(state.plan, state.signer_policy(signer.id), now)
        if current is policy.SignerStatus.TO_SIGN and signer.user_id is not None:
            notify(
                db,
                sender,
                {signer.user_id},
                NotificationTitle.SIGNATURE_TO_SIGN,
                path=SIGNATURES_PATH,
            )


def invite_external(request: Request, email: str, token: str) -> None:
    try:
        request.app.state.mail_sender.send(
            (email,),
            NotificationAction(NotificationTitle.SIGNATURE_TO_SIGN, JiniPath(f"/signer/{token}")),
        )
    except MailSendError:
        logger.warning("Invitation à signer non envoyée à un signataire externe")


def _store_pdf(
    request: Request, db: Session, data: bytes, name: str, owner: uuid.UUID, at: datetime
) -> StoredFile:
    key = f"signatures/{at:%Y/%m}/{uuid.uuid4()}"
    _store(request).put(key, data, "application/pdf")
    row = StoredFile(
        storage_key=key,
        original_name=name,
        kind="pdf",
        size_bytes=len(data),
        sha256=hashlib.sha256(data).digest(),
        uploaded_by=owner,
        uploaded_at=at,
    )
    db.add(row)
    db.flush()
    return row


def fields_of(db: Session, signer_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[SignatureField]]:
    found: dict[uuid.UUID, list[SignatureField]] = {i: [] for i in signer_ids}
    if signer_ids:
        for field in db.scalars(
            select(SignatureField)
            .where(SignatureField.signer_id.in_(signer_ids))
            .order_by(SignatureField.position)
        ):
            found[field.signer_id].append(field)
    return found


def as_policy_fields(fields: list[SignatureField]) -> list[policy.Field]:
    return [policy.Field(f.id, f.label, f.kind, f.required, f.expected) for f in fields]


def store_values(db: Session, values: dict[uuid.UUID, str], at: datetime) -> None:
    for field_id, value in values.items():
        db.add(SignatureFieldValue(field_id=field_id, value=value, filled_at=at))


def value_lines(db: Session, state: "State", skip: set[uuid.UUID] | None = None) -> list[str]:
    """Valeurs saisies, par signataire, pour la page gravée et le certificat."""
    fields = fields_of(db, [s.id for s in state.signers])
    ids = [f.id for group in fields.values() for f in group]
    if not ids:
        return []
    values = {
        v.field_id: v.value
        for v in db.scalars(
            select(SignatureFieldValue).where(SignatureFieldValue.field_id.in_(ids))
        )
    }
    names = _names(db, {s.user_id for s in state.signers if s.user_id})
    lines: list[str] = []
    for signer in state.signers:
        # Les champs déjà écrits à leur emplacement ne sont pas répétés.
        group = [f for f in fields.get(signer.id, []) if not (skip and f.id in skip)]
        if not group:
            continue
        who = names.get(signer.user_id, signer.name) if signer.user_id else signer.name
        lines.append(f"{who} :")
        for field in group:
            shown = values.get(field.id, "")
            if field.kind == "checkbox":
                shown = "coché" if shown == "oui" else "non coché"
            lines.append(f"  {field.label} : {shown}")
    return lines


# Heure de Libreville : UTC+1 toute l'année (pas d'heure d'été au Gabon).
def placements_of(
    db: Session, signer_ids: list[uuid.UUID]
) -> dict[tuple[uuid.UUID, uuid.UUID | None], SignaturePlacement]:
    """Emplacements par (signataire, champ) ; champ vide : zone de la signature dessinée."""
    if not signer_ids:
        return {}
    return {
        (p.signer_id, p.field_id): p
        for p in db.scalars(
            select(SignaturePlacement).where(SignaturePlacement.signer_id.in_(signer_ids))
        )
    }


def placed_stamps(
    db: Session,
    state: "State",
    placed: dict[tuple[uuid.UUID, uuid.UUID | None], SignaturePlacement],
) -> list[certificate.Stamp]:
    """Valeurs et signatures dessinées à écrire aux emplacements choisis par l'émetteur."""
    if not placed:
        return []
    fields = {
        f.id: f for group in fields_of(db, [s.id for s in state.signers]).values() for f in group
    }
    values = {
        v.field_id: v.value
        for v in db.scalars(
            select(SignatureFieldValue).where(SignatureFieldValue.field_id.in_(list(fields)))
        )
    }
    drawn = {
        d.signer_id: json.loads(d.strokes)
        for d in db.scalars(
            select(SignatureDrawing).where(
                SignatureDrawing.signer_id.in_([s.id for s in state.signers])
            )
        )
    }
    stamps = []
    for (signer_id, field_id), p in placed.items():
        box = (p.page, float(p.x), float(p.y), float(p.width), float(p.height))
        if field_id is None:
            if signer_id in drawn:
                stamps.append(certificate.Stamp(*box, strokes=drawn[signer_id]))
            continue
        value = values.get(field_id)
        if value is None:
            continue
        if fields[field_id].kind == "checkbox":
            value = "X" if value == "oui" else ""
        stamps.append(certificate.Stamp(*box, text=value))
    return stamps


LIBREVILLE = timezone(timedelta(hours=1), "WAT")


def drawing_entries(
    db: Session, state: "State"
) -> list[tuple[str, str, list[list[list[float]]], uuid.UUID]]:
    """(nom, date à l'heure de Libreville, tracés) de chaque signataire qui a dessiné."""
    ids = [s.id for s in state.signers]
    drawn = {
        d.signer_id: json.loads(d.strokes)
        for d in db.scalars(select(SignatureDrawing).where(SignatureDrawing.signer_id.in_(ids)))
    }
    if not drawn:
        return []
    names = _names(db, {s.user_id for s in state.signers if s.user_id})
    signed = {e.signer_id: e.occurred_at for e in state.events if e.kind == "signed"}
    entries = []
    for signer in state.signers:
        if signer.id not in drawn or signer.id not in signed:
            continue
        who = names.get(signer.user_id, signer.name) if signer.user_id else signer.name
        when = signed[signer.id].astimezone(LIBREVILLE).strftime("signé le %d/%m/%Y à %H:%M")
        entries.append((who, when, drawn[signer.id], signer.id))
    return entries


def identity_of(db: Session, signer: SignatureSigner) -> tuple[str, str]:
    """Nom et adresse du signataire : son profil pour un compte Jini, sinon ceux de l'envoi."""
    if signer.user_id is None:
        return signer.name or "", signer.email or ""
    return profile_identity(db, signer.user_id)


def profile_identity(db: Session, user_id: uuid.UUID) -> tuple[str, str]:
    profile = db.scalar(select(PersonProfile).where(PersonProfile.user_id == user_id))
    if profile is None:
        return "", ""
    return f"{profile.given_name} {profile.family_name}", profile.email or ""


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


def certificate_lines(db: Session, state: State, sealed_at: datetime) -> list[str]:
    row = state.row
    names = _names(db, {s.user_id for s in state.signers if s.user_id} | {row.created_by})
    lines = [
        "Certificat de preuve de signature électronique - Jini (TaxiPay)",
        "",
        f"Document : {row.title}",
        f"Empreinte SHA-256 du document signé : {row.document_sha256.hex()}",
        f"Code de vérification : {row.verification_code}",
        f"Demande émise par {names.get(row.created_by, '')} "
        f"le {row.created_at:%d/%m/%Y à %H:%M} UTC",
        f"Ordre de signature : {'chacun son tour' if row.sequential else 'en parallèle'}",
        "",
        "Signataires :",
    ]
    for signer in state.signers:
        event = next(
            (e for e in state.events if e.kind == "signed" and e.signer_id == signer.id), None
        )
        who = names.get(signer.user_id, signer.name) if signer.user_id else signer.name
        if event is None:
            continue
        lines += [
            f"- {who}{' (externe)' if signer.email else ''}",
            f"  signé le {event.occurred_at:%d/%m/%Y à %H:%M:%S} UTC, "
            f"identification : {METHODS.get(event.method or '', event.method or '')}",
            f"  consentement (SHA-256 du texte exact) : {(event.consent_sha256 or b'').hex()}",
        ]
    filled = value_lines(db, state)
    if filled:
        lines += ["", "Informations saisies par les signataires :", *filled]
    lines += [
        "",
        "Texte du consentement accepté par chaque signataire :",
        policy.consent(row.document_sha256.hex()),
        "",
        f"Scellé par Jini le {sealed_at:%d/%m/%Y à %H:%M:%S} UTC (signature PDF PAdES de",
        "l'entreprise ; horodatage par une autorité tierce si configuré).",
        "Chaque étape est inscrite dans la chaîne d'audit de Jini et ancrée hors du serveur.",
        "",
        "Limite : la valeur juridique de cette signature repose sur la traçabilité jusqu'à la",
        "personne (D8) et n'a pas encore été confirmée par un avocat (PROVISOIRE).",
    ]
    return lines


def finalize(request: Request, db: Session, state: State, at: datetime) -> bool:
    """Tous ont signé : certificat, scellement, copies. Faux si le scellement est impossible."""
    settings: Settings = request.app.state.settings
    row = state.row
    original = db.get(StoredFile, row.file_id)
    if original is None:
        return False
    data = _store(request).get(original.storage_key)
    if hashlib.sha256(data).digest() != row.document_sha256:
        logger.error("Document à sceller altéré dans le stockage : %s", row.id)
        return False
    placed = placements_of(db, [s.id for s in state.signers])
    data = certificate.stamp_pages(data, placed_stamps(db, state, placed))
    drawings = [d for d in drawing_entries(db, state) if (d[3], None) not in placed]
    if drawings:
        # Signatures dessinées (visuelles), redessinées en vecteurs, avant le scellement.
        data = certificate.append_signatures_page(
            data, f"Signatures - {row.title}", [d[:3] for d in drawings]
        )
    filled = value_lines(db, state, skip={k[1] for k in placed if k[1] is not None})
    if filled:
        # Les valeurs saisies sont gravées sur une page ajoutée, avant le scellement.
        title = f"Informations saisies par les signataires - {row.title}"
        data = certificate.append_page(data, [title, "", *filled])
    proof = certificate.render(certificate_lines(db, state, at))
    try:
        sealed_doc = seal(data, settings, f"Signé dans Jini, code {row.verification_code}")
        sealed_proof = seal(proof, settings, f"Certificat de preuve, code {row.verification_code}")
    except SealUnavailableError:
        logger.error("Scellement impossible : certificat d'entreprise absent")
        return False
    except Exception:
        logger.exception("Scellement échoué, à reprendre")
        return False
    doc_file = _store_pdf(
        request, db, sealed_doc, f"{row.title[:100]} (signé).pdf", row.created_by, at
    )
    proof_file = _store_pdf(
        request, db, sealed_proof, "certificat-de-preuve.pdf", row.created_by, at
    )
    db.add(
        SignatureResult(
            request_id=row.id,
            file_id=doc_file.id,
            certificate_file_id=proof_file.id,
            sha256=hashlib.sha256(sealed_doc).digest(),
            sealed_at=at,
        )
    )
    db.add(SignatureEvent(request_id=row.id, kind="sealed", occurred_at=at))
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="signature.sealed",
        actor_id=None,
        resource_type="signature_request",
        resource_id=row.id,
        occurred_at=at,
        after={"file_id": doc_file.id, "certificate_file_id": proof_file.id},
    )
    request_anchor(db, "signature.sealed", at)
    _send_copies(request, db, state, sealed_doc, sealed_proof)
    return True


def _send_copies(request: Request, db: Session, state: State, doc: bytes, proof: bytes) -> None:
    """Copie immédiate à chaque signataire (D15) : document et certificat scellés."""
    emails = {s.email for s in state.signers if s.email}
    internal = {s.user_id for s in state.signers if s.user_id}
    if internal:
        emails |= {
            e
            for e in db.scalars(
                select(PersonProfile.email).where(PersonProfile.user_id.in_(internal))
            )
            if e
        }
    if not emails:
        return
    template = SignedDocumentCopy(
        Attachment("document-signe.pdf", AttachmentType.PDF, doc),
        Attachment("certificat-de-preuve.pdf", AttachmentType.PDF, proof),
        VerificationCode(state.row.verification_code),
        JiniPath("/verifier"),
    )
    for email in sorted(emails):
        try:
            request.app.state.mail_sender.send((email,), template)
        except (MailSendError, ValueError):
            logger.warning("Copie signée non envoyée à un signataire")


def now_utc() -> datetime:
    return datetime.now(UTC)
