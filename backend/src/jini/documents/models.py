"""Versions de modèles et documents créés (SPEC §6.H, RG-28, ADR-0048), en ajout seul.

- `template_versions` : chaque version d'un modèle (DOCX) et sa validation. La dernière ligne d'un
  code vaut ; un modèle de départ sans ligne est la version 0, provisoire.
- `generated_documents` : quel document a été créé, avec quelle version. Les valeurs saisies ne
  sont pas gardées à part : elles sont dans le PDF.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    String,
    Text,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.files.models import StoredFile
from jini.identity.models import User


class TemplateVersion(Base):
    __tablename__ = "template_versions"
    __table_args__ = (
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("status IN ('provisional', 'validated')", name="status_known"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    code: Mapped[str] = mapped_column(String(40), index=True)
    name: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    payslip: Mapped[bool] = mapped_column(Boolean)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id))
    rationale: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class GeneratedDocument(Base):
    __tablename__ = "generated_documents"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    template_code: Mapped[str] = mapped_column(String(40))
    template_version: Mapped[int] = mapped_column(Integer)
    provisional: Mapped[bool] = mapped_column(Boolean)
    title: Mapped[str] = mapped_column(String(160))
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id), unique=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
