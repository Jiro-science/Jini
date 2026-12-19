"""Pôles et fiches des personnes (SPEC §8.2, §8.3, ticket #20)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.files.models import StoredFile
from jini.identity.models import User


class Department(Base):
    """Pôle : jamais supprimé, désactivé. `code` est fixé à la création (journal d'audit)."""

    __tablename__ = "departments"
    # Deux pôles actifs ne portent jamais le même nom (casse ignorée).
    __table_args__ = (
        Index(
            "uq_departments_active_name",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("active"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PersonProfile(Base):
    """Fiche d'une personne, hors de la chaîne (D48) : seule la chaîne garde l'UUID."""

    __tablename__ = "person_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), primary_key=True)
    given_name: Mapped[str] = mapped_column(String(80))
    family_name: Mapped[str] = mapped_column(String(80))
    # Pour les invitations et alertes (#14, #16, #19) ; jamais renvoyée par l'annuaire.
    email: Mapped[str | None] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PersonPhoto(Base):
    """Photo choisie pour l'organigramme, en ajout seul : la dernière ligne vaut ; sans fichier,
    la personne a retiré sa photo."""

    __tablename__ = "person_photos"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(StoredFile.id))
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
