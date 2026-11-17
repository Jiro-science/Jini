"""Fichiers téléversés et liens de téléchargement temporaires (SPEC §4.7, §8, RG-19).

- `files` : en ajout seul (ni UPDATE ni DELETE pour le rôle applicatif) ; le contenu est dans le
  bucket privé, sous une clé régénérée. Le nom d'origine n'est gardé que pour l'affichage.
- `file_links` : jeton à usage unique (seule son empreinte est gardée), lié à une personne,
  valable quelques secondes ; purgé avec les données techniques (ADR-0010).
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, LargeBinary, String, text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.files.types import FileKind
from jini.identity.models import User

KINDS = tuple(kind.value for kind in FileKind)


class StoredFile(Base):
    __tablename__ = "files"
    __table_args__ = (
        CheckConstraint(f"kind IN {KINDS}", name="kind_known"),
        CheckConstraint("confidentiality IN ('confidential')", name="confidentiality_known"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        CheckConstraint("octet_length(sha256) = 32", name="sha256_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    storage_key: Mapped[str] = mapped_column(String(128), unique=True)
    original_name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(8))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[bytes] = mapped_column(LargeBinary(32))
    # Niveaux de confidentialité : coffre-fort (lot 5). D'ici là, tout fichier est confidentiel :
    # chaque téléchargement est audité (RG-19).
    confidentiality: Mapped[str] = mapped_column(String(16), server_default="confidential")
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FileLink(Base):
    __tablename__ = "file_links"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(StoredFile.id), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
