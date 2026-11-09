"""Comptes, sessions et demandes de connexion.

Aucune donnée d'authentification n'est stockée par Jini (SPEC §8.2) : ni mot de passe, ni secret
de second facteur, ni jeton de Zitadel. La table `sessions` ne garde que l'empreinte SHA-256 du
cookie de session ; `login_requests` efface son vérificateur PKCE et son nonce dès l'usage.
`sessions` et `login_requests` sont des tables techniques, purgées par un rôle dédié (ADR-0010).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    LargeBinary,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base

STATUTS_COMPTE = ("active", "disabled")
FINS_DE_SESSION = ("logout", "expired", "revoked")


class User(Base):
    """Compte Jini, relié à l'identité Zitadel par `idp_subject` (claim `sub`)."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint(f"status IN {STATUTS_COMPTE}", name="status_known"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    idp_subject: Mapped[str] = mapped_column(String(255), unique=True)
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserSession(Base):
    """Session de navigateur. Le cookie porte un jeton aléatoire ; la base, son empreinte."""

    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint(
            f"end_reason IS NULL OR end_reason IN {FINS_DE_SESSION}", name="end_reason_known"
        ),
        CheckConstraint("(ended_at IS NULL) = (end_reason IS NULL)", name="ended_with_reason"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    auth_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    amr: Mapped[list[str]] = mapped_column(ARRAY(String(32)), server_default="{}")
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(16))


class LoginRequest(Base):
    """Demande de connexion en cours : relie le retour de Zitadel au navigateur qui l'a lancée."""

    __tablename__ = "login_requests"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    state: Mapped[str] = mapped_column(String(64), unique=True)
    # Effacés (NULL) dès que la demande est utilisée : rien d'utile ne reste en base.
    nonce: Mapped[str | None] = mapped_column(String(64))
    code_verifier: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
