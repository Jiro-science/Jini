"""Coffre-fort documentaire (SPEC §6.F) : documents en ajout seul.

Un document pointe vers un fichier vérifié (`files`) ; une nouvelle version en remplace une
autre par `replaces_id`, sans rien effacer. Les avis d'échéance gardent la trace des alertes
déjà envoyées (une par document et par type).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.files.models import StoredFile
from jini.identity.models import User
from jini.organisation.models import Department

LEVELS_SQL = "('all', 'management_and_shareholders', 'management', 'founders')"
CATEGORIES_SQL = (
    "('statutes', 'shareholders_agreement', 'rccm', 'contract', 'insurance', "
    "'employment_contract', 'official_id', 'other')"
)


class VaultDocument(Base):
    __tablename__ = "vault_documents"
    __table_args__ = (
        CheckConstraint(f"confidentiality IN {LEVELS_SQL}", name="confidentiality_known"),
        CheckConstraint(f"category IN {CATEGORIES_SQL}", name="category_known"),
        # Pièce d'identité (D47) : fondateurs seulement, même en cas d'erreur du code.
        CheckConstraint(
            "category <> 'official_id' OR confidentiality = 'founders'", name="identity_restricted"
        ),
        CheckConstraint("char_length(title) BETWEEN 2 AND 160", name="title_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    title: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(32))
    confidentiality: Mapped[str] = mapped_column(String(32))
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id), unique=True)
    expires_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    # Vrai : le public est dans `vault_audiences` (porteur, 18/11/2026) ; faux : le niveau.
    audience_set: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"))
    # Document sensible (porteur, 18/11/2026) : jamais ouvert à tous ni à tous les employés.
    sensitive: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("true"))
    # Document personnel (porteur, 18/11/2026) : la personne concernée.
    concerns_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    replaces_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jini.vault_documents.id"), unique=True
    )
    added_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class VaultExpiryNotice(Base):
    __tablename__ = "vault_expiry_notices"
    __table_args__ = (
        UniqueConstraint("document_id", "kind"),
        CheckConstraint("kind IN ('expiring', 'expired')", name="kind_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(VaultDocument.id))
    kind: Mapped[str] = mapped_column(String(16))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class VaultAudience(Base):
    """Public d'un document (porteur, 18/11/2026 : « les personnes appropriées ») : un rôle, un
    pôle ou une personne par ligne, en ajout seul. Un document sans ligne garde son niveau."""

    __tablename__ = "vault_audiences"
    __table_args__ = (
        CheckConstraint(
            "(role IS NOT NULL)::int + (department_id IS NOT NULL)::int "
            "+ (user_id IS NOT NULL)::int = 1",
            name="one_target",
        ),
        CheckConstraint(
            "role IS NULL OR role IN ('all', 'president', 'general_manager', 'finance', "
            "'department_head', 'employee', 'founder', 'external_shareholder')",
            name="role_known",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(VaultDocument.id), index=True)
    role: Mapped[str | None] = mapped_column(String(32))
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Department.id))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
