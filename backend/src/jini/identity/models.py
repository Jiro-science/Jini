"""Comptes, sessions et demandes de connexion.

Aucune donnée d'authentification n'est stockée par Jini (SPEC §8.2) : ni mot de passe, ni secret
de second facteur. Le backend garde l'ID token côté serveur pendant la session (SPEC §10.2 : il
sert à fermer la session Zitadel à la déconnexion) et l'efface dès qu'elle se termine. La table
`sessions` ne garde que l'empreinte SHA-256 du cookie ; `login_requests` efface son vérificateur
PKCE et son nonce dès l'usage ou l'expiration.
`sessions` et `login_requests` sont des tables techniques, purgées par un rôle dédié (ADR-0010).
"""

import uuid
from datetime import datetime
from typing import Literal, get_args

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.identity.roles import Capacity, Function

# `pending` : compte créé par un lien d'inscription, sans droit ni accès, en attente d'une
# décision qui lui donne une qualité ou une fonction (#19, RG-36).
UserStatus = Literal["active", "disabled", "pending"]
SessionEndReason = Literal["logout", "expired", "revoked"]
USER_STATUSES = get_args(UserStatus)
SESSION_END_REASONS = get_args(SessionEndReason)


class User(Base):
    """Compte Jini, relié à l'identité Zitadel par `idp_subject` (claim `sub`)."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint(f"status IN {USER_STATUSES}", name="status_known"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    idp_subject: Mapped[str] = mapped_column(String(255), unique=True)
    status: Mapped[UserStatus] = mapped_column(String(16), server_default="active")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserSession(Base):
    """Session de navigateur. Le cookie porte un jeton aléatoire ; la base, son empreinte."""

    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint(
            f"end_reason IS NULL OR end_reason IN {SESSION_END_REASONS}", name="end_reason_known"
        ),
        CheckConstraint("(ended_at IS NULL) = (end_reason IS NULL)", name="ended_with_reason"),
        CheckConstraint(
            "passkey_count IS NULL OR passkey_count >= 0", name="passkey_count_positive"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    # Passkeys enregistrées dans Zitadel, relevées à la connexion et à la demande de la personne
    # (ADR-0023) ; NULL si Zitadel n'a pas répondu : un rôle sensible reste alors en attente.
    passkey_count: Mapped[int | None] = mapped_column(SmallInteger)
    csrf_token: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    auth_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    amr: Mapped[list[str]] = mapped_column(ARRAY(String(32)), server_default="{}")
    # ID token de Zitadel, côté serveur seulement, effacé (NULL) dès la fin de la session.
    id_token: Mapped[str | None] = mapped_column(Text)
    # Connexion précédente du compte, figée à l'ouverture (affichée dans « Mon compte »).
    previous_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[SessionEndReason | None] = mapped_column(String(16))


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


FUNCTIONS = tuple(str(f) for f in Function)
CAPACITIES = tuple(str(c) for c in Capacity)


class FunctionAssignment(Base):
    """Fonction datée d'une personne (SPEC §3.1) : en cours entre `started_at` et `ended_at`.
    Établie par une décision du registre (`decision_id`, #17) ou par l'initialisation
    (`bootstrap_run_id`, #16) ;
    `department_id` : pôle de la fonction (#20), clé étrangère vers `departments`."""

    __tablename__ = "function_assignments"
    __table_args__ = (
        CheckConstraint(f"function IN {FUNCTIONS}", name="function_known"),
        CheckConstraint("ended_at IS NULL OR ended_at > started_at", name="dates_ordered"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    function: Mapped[str] = mapped_column(String(32))
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jini.departments.id"))
    decision_id: Mapped[uuid.UUID | None] = mapped_column()
    # Fonction ou qualité créée par l'initialisation : sans droit avant sa confirmation (ADR-0022).
    bootstrap_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jini.bootstrap_runs.id"), index=True
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CapacityAssignment(Base):
    """Qualité datée (fondateur, associé extérieur). RG-02 (au moins une action effective)
    s'appliquera avec le registre du capital, au lot 2 (ADR-0018)."""

    __tablename__ = "capacity_assignments"
    __table_args__ = (
        CheckConstraint(f"capacity IN {CAPACITIES}", name="capacity_known"),
        CheckConstraint("ended_at IS NULL OR ended_at > started_at", name="dates_ordered"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    capacity: Mapped[str] = mapped_column(String(32))
    decision_id: Mapped[uuid.UUID | None] = mapped_column()
    # Fonction ou qualité créée par l'initialisation : sans droit avant sa confirmation (ADR-0022).
    bootstrap_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jini.bootstrap_runs.id"), index=True
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RoleRightChange(Base):
    """Droit accordé ou retiré à un rôle par une décision du registre, à son effet (porteur,
    18/11/2026). En ajout seul : la dernière ligne d'un couple (rôle, droit) fait foi. La
    décision qui l'a prévu porte la confirmation d'un fondateur (`policies.decisions`)."""

    __tablename__ = "role_right_changes"
    __table_args__ = (CheckConstraint("role <> 'tech_admin'", name="never_tech_admin"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    role: Mapped[str] = mapped_column(String(32))
    permission: Mapped[str] = mapped_column(String(64))
    granted: Mapped[bool] = mapped_column(Boolean)
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jini.decisions.id"), index=True)
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
