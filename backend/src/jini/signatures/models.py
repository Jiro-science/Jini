"""Signature électronique (SPEC §6.H, lot 6) : tout en ajout seul.

- `signature_requests` : la demande ; le PDF est figé par son empreinte SHA-256 ; un code de
  vérification public permet à un tiers de contrôler le document signé.
- `signature_signers` : les signataires, internes (compte) ou externes (adresse, nom) ; pour un
  externe, l'empreinte du jeton de son lien personnel (jamais le jeton).
- `signature_events` : chaque étape (envoi, consultation, code envoyé, signature, refus,
  annulation, fin, scellement) ; pour une signature, l'empreinte du consentement exact et celle du
  document. IP et appareil vont au journal d'audit, hors de la chaîne (purgeables).
- `signature_codes` et `signature_code_attempts` : code à usage unique d'un externe (empreinte
  seulement) et chaque essai.
- `signature_results` : le PDF final scellé et son empreinte.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.files.models import StoredFile
from jini.identity.models import User

EVENT_KINDS = (
    "sent",
    "viewed",
    "code_sent",
    "signed",
    "declined",
    "cancelled",
    "completed",
    "sealed",
)


class SignatureRequest(Base):
    __tablename__ = "signature_requests"
    __table_args__ = (
        CheckConstraint("char_length(title) BETWEEN 2 AND 160", name="title_length"),
        CheckConstraint("octet_length(document_sha256) = 32", name="digest_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    title: Mapped[str] = mapped_column(String(160))
    message: Mapped[str | None] = mapped_column(Text)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id))
    document_sha256: Mapped[bytes] = mapped_column(LargeBinary(32))
    sequential: Mapped[bool] = mapped_column(Boolean)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Code public de vérification, format XXXX-XXXX-XXXX-XXXX (base32 Crockford), unique.
    verification_code: Mapped[str] = mapped_column(String(19), unique=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SignatureSigner(Base):
    __tablename__ = "signature_signers"
    __table_args__ = (
        CheckConstraint("(user_id IS NULL) <> (email IS NULL)", name="account_or_email"),
        CheckConstraint("(email IS NULL) = (token_hash IS NULL)", name="external_has_link"),
        UniqueConstraint("request_id", "position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(SignatureRequest.id), index=True)
    position: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id), index=True)
    email: Mapped[str | None] = mapped_column(String(254))
    name: Mapped[str] = mapped_column(String(160))
    token_hash: Mapped[bytes | None] = mapped_column(LargeBinary(32), unique=True)


class SignatureEvent(Base):
    __tablename__ = "signature_events"
    __table_args__ = (
        CheckConstraint(f"kind IN {EVENT_KINDS}", name="kind_known"),
        CheckConstraint(
            "kind NOT IN ('declined', 'cancelled') OR char_length(reason) >= 3",
            name="reason_required",
        ),
        CheckConstraint(
            "kind <> 'signed' OR (consent_sha256 IS NOT NULL AND document_sha256 IS NOT NULL)",
            name="signature_proof",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(SignatureRequest.id), index=True)
    signer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(SignatureSigner.id))
    kind: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    consent_sha256: Mapped[bytes | None] = mapped_column(LargeBinary(32))
    document_sha256: Mapped[bytes | None] = mapped_column(LargeBinary(32))
    # Méthode d'identification du signataire : `reauthentication` (interne) ou `email_code`.
    method: Mapped[str | None] = mapped_column(String(32))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SignatureCode(Base):
    __tablename__ = "signature_codes"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    signer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(SignatureSigner.id), index=True)
    code_hash: Mapped[bytes] = mapped_column(LargeBinary(32))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SignatureCodeAttempt(Base):
    __tablename__ = "signature_code_attempts"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    code_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(SignatureCode.id), index=True)
    success: Mapped[bool] = mapped_column(Boolean)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SignatureResult(Base):
    __tablename__ = "signature_results"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(SignatureRequest.id), unique=True)
    # Document scellé et certificat de preuve scellé (fichiers vérifiés, stockage privé).
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id))
    certificate_file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id))
    sha256: Mapped[bytes] = mapped_column(LargeBinary(32))
    sealed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SignatureField(Base):
    """Champ à remplir par un signataire (porteur, 18/11/2026) ; défini à l'envoi."""

    __tablename__ = "signature_fields"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('text', 'date', 'checkbox', 'mention', 'address', 'number', 'phone', "
            "'id_number', 'full_name', 'email', 'signing_date', 'amount')",
            name="kind_known",
        ),
        CheckConstraint("char_length(label) BETWEEN 2 AND 80", name="label_length"),
        CheckConstraint("kind <> 'mention' OR expected IS NOT NULL", name="mention_text"),
        UniqueConstraint("signer_id", "position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    signer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(SignatureSigner.id), index=True)
    position: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(16))
    required: Mapped[bool] = mapped_column(Boolean)
    expected: Mapped[str | None] = mapped_column(String(120))


class SignatureFieldValue(Base):
    """Valeur saisie à la signature, en ajout seul ; une seule par champ."""

    __tablename__ = "signature_field_values"
    __table_args__ = (CheckConstraint("char_length(value) <= 200", name="value_length"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    field_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(SignatureField.id), unique=True)
    value: Mapped[str] = mapped_column(Text)
    filled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SignatureReminder(Base):
    """Avis déjà envoyés par le suivi quotidien (relance, expiration) : une fois chacun."""

    __tablename__ = "signature_reminders"
    __table_args__ = (
        CheckConstraint("kind IN ('reminder', 'expired')", name="kind_known"),
        UniqueConstraint("request_id", "signer_id", "kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(SignatureRequest.id), index=True)
    signer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(SignatureSigner.id))
    kind: Mapped[str] = mapped_column(String(16))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SignatureDrawing(Base):
    """Signature dessinée d'un signataire (visuelle seulement), tracés normalisés en JSON."""

    __tablename__ = "signature_drawings"
    __table_args__ = (CheckConstraint("char_length(strokes) <= 60000", name="strokes_length"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    signer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(SignatureSigner.id), unique=True)
    strokes: Mapped[str] = mapped_column(Text)
    drawn_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SignaturePlacement(Base):
    """Emplacement choisi par l'émetteur sur une page du PDF (porteur, 18/11/2026 : « placer des
    champs dans un endroit précis ») : un champ à remplir, ou la zone de signature dessinée d'un
    signataire (`field_id` vide). Coordonnées normalisées (0 à 1), origine en haut à gauche."""

    __tablename__ = "signature_placements"
    __table_args__ = (
        CheckConstraint("page >= 0", name="page_positive"),
        CheckConstraint(
            "x >= 0 AND y >= 0 AND width > 0 AND height > 0 AND x + width <= 1 AND y + height <= 1",
            name="inside_page",
        ),
        UniqueConstraint("signer_id", "field_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    signer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(SignatureSigner.id), index=True)
    field_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(SignatureField.id))
    page: Mapped[int] = mapped_column(Integer)
    x: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    y: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    width: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    height: Mapped[Decimal] = mapped_column(Numeric(5, 4))
