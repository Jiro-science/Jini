"""Partenaires (SPEC §6.I, #167) : fiches, statuts, commentaires et signatures, en ajout seul.

Le statut d'une fiche est le dernier de son historique ; rien ne s'efface.
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, String, Text
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.identity.models import User
from jini.organisation.models import Department
from jini.signatures.models import SignatureRequest

STATUSES_SQL = "('targeted', 'in_discussion', 'to_sign', 'signed', 'ended')"


class Partner(Base):
    __tablename__ = "partners"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 2 AND 160", name="name_length"),
        CheckConstraint("char_length(reason) BETWEEN 3 AND 2000", name="reason_length"),
        CheckConstraint("contact IS NULL OR char_length(contact) <= 300", name="contact_short"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(160))
    # Contact chez le partenaire (nom, téléphone ou adresse) : le strict nécessaire.
    contact: Mapped[str | None] = mapped_column(Text)
    # Pourquoi : l'intérêt du partenariat (§6.I).
    reason: Mapped[str] = mapped_column(Text)
    referent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PartnerDepartment(Base):
    """Pôles concernés : leurs membres voient la fiche."""

    __tablename__ = "partner_departments"

    partner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Partner.id), primary_key=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Department.id), primary_key=True)


class PartnerStatusChange(Base):
    """Historique des statuts : par le référent avec un pourquoi, ou par la signature."""

    __tablename__ = "partner_status_changes"
    __table_args__ = (
        CheckConstraint(f"status IN {STATUSES_SQL}", name="status_known"),
        CheckConstraint("char_length(reason) BETWEEN 3 AND 1000", name="reason_length"),
        # `signed` ne vient que d'une demande de signature scellée.
        CheckConstraint(
            "(status = 'signed') = (request_id IS NOT NULL)", name="signed_by_signature"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    # Ordre d'inscription : deux changements peuvent avoir la même date.
    seq: Mapped[int] = mapped_column(BigInteger, Identity())
    partner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Partner.id), index=True)
    status: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    request_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(SignatureRequest.id))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PartnerComment(Base):
    __tablename__ = "partner_comments"
    __table_args__ = (CheckConstraint("char_length(body) BETWEEN 1 AND 2000", name="body_length"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    partner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Partner.id), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PartnerSignature(Base):
    """Lien partenaire ↔ demande de signature : à la fin du scellement, la fiche passe à
    `signed` et le PDF signé est rangé au coffre-fort."""

    __tablename__ = "partner_signatures"

    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(SignatureRequest.id), primary_key=True)
    partner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Partner.id), index=True)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
