"""Décisions inscrites et leurs confirmations (#17, ADR-0017), en ajout seul.

Une décision est prise hors de Jini ; Jini l'inscrit (date, intitulé, résumé, document lié).
Inscrite par le Président, elle prend effet tout de suite ; par la finance, à la confirmation du
Président. Seul effet pour l'instant : lever ou annuler un mouvement de capital suspendu (§5.2).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from jini.capital.models import CapitalMovement
from jini.db.base import Base
from jini.files.models import StoredFile
from jini.identity.models import User


class Decision(Base):
    __tablename__ = "decisions"
    __table_args__ = (
        CheckConstraint("char_length(title) BETWEEN 3 AND 200", name="title_length"),
        CheckConstraint("char_length(summary) BETWEEN 3 AND 2000", name="summary_length"),
        CheckConstraint(
            "capital_outcome IS NULL OR capital_outcome IN ('lift', 'cancel')",
            name="capital_outcome_known",
        ),
        CheckConstraint(
            "(capital_movement_id IS NULL) = (capital_outcome IS NULL)",
            name="capital_effect_complete",
        ),
        CheckConstraint(
            "form IS NULL OR form IN ('assembly', 'written_consultation', 'unanimous_act', "
            "'president')",
            name="form_known",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    decided_on: Mapped[date] = mapped_column(Date)
    title: Mapped[str] = mapped_column(String(200))
    # Texte libre chaîné : jamais de donnée personnelle inutile (rappel affiché à la saisie).
    summary: Mapped[str] = mapped_column(Text)
    file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(StoredFile.id))
    capital_movement_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(CapitalMovement.id))
    capital_outcome: Mapped[str | None] = mapped_column(String(8))
    # Registre complet (lot 5, #17) : forme de la décision et motifs (texte libre chaîné).
    form: Mapped[str | None] = mapped_column(String(32))
    grounds: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DecisionConfirmation(Base):
    __tablename__ = "decision_confirmations"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Decision.id), unique=True)
    confirmed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DecisionEffect(Base):
    """Effet d'une décision sur une valeur statutaire ou une distribution suspendue (§5.2, §5.5) :
    la lever (le délai reprend) ou l'annuler. Une décision a au plus un effet ; la cible est
    désignée par son type et son identifiant (ses tables dépendent du registre des décisions)."""

    __tablename__ = "decision_effects"
    __table_args__ = (
        CheckConstraint(
            "target_type IN ('statutory_change', 'dividend_distribution')",
            name="target_type_known",
        ),
        CheckConstraint("outcome IN ('lift', 'cancel')", name="outcome_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Decision.id), unique=True)
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[uuid.UUID] = mapped_column(index=True)
    outcome: Mapped[str] = mapped_column(String(8))


class DecisionAppointment(Base):
    """Ce que prévoit une décision pour une personne (§5.4, ADR-0017, #18) : nomination à une
    fonction de direction, fin de fonction, qualité. Les fonctions et qualités en découlent à
    l'effet de la décision ; le pouvoir ne s'attribue jamais autrement."""

    __tablename__ = "decision_appointments"
    __table_args__ = (
        CheckConstraint("kind IN ('appoint', 'end_function', 'grant_capacity')", name="kind_known"),
        CheckConstraint(
            "(kind IN ('grant_capacity', 'end_capacity')) = (capacity IS NOT NULL) "
            "AND (kind IN ('grant_capacity', 'end_capacity')) = (function IS NULL)",
            name="target_once",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Decision.id), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    function: Mapped[str | None] = mapped_column(String(32))
    capacity: Mapped[str | None] = mapped_column(String(32))
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jini.departments.id"))


class DecisionRoleRight(Base):
    """Droit qu'une décision prévoit d'accorder ou de retirer à un rôle (porteur, 18/11/2026).
    À l'effet de la décision (confirmée par un fondateur), il devient un `RoleRightChange`."""

    __tablename__ = "decision_role_rights"
    __table_args__ = (CheckConstraint("role <> 'tech_admin'", name="never_tech_admin"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Decision.id), index=True)
    role: Mapped[str] = mapped_column(String(32))
    permission: Mapped[str] = mapped_column(String(64))
    granted: Mapped[bool] = mapped_column(Boolean)


FORMS = ("assembly", "written_consultation", "unanimous_act", "president")
LINK_TYPES = ("objective", "asset", "signature_request", "vault_document")


class DecisionParticipant(Base):
    """Participant à une décision (#17) : un compte de Jini, ou un nom (invité, représentant)."""

    __tablename__ = "decision_participants"
    __table_args__ = (
        CheckConstraint("(user_id IS NULL) <> (name IS NULL)", name="account_or_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Decision.id), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    name: Mapped[str | None] = mapped_column(String(160))


class DecisionLink(Base):
    """Lien d'une décision vers un objectif, un bien, une signature ou un document (#17)."""

    __tablename__ = "decision_links"
    __table_args__ = (
        CheckConstraint(
            "target_type IN ('objective', 'asset', 'signature_request', 'vault_document')",
            name="target_known",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Decision.id), index=True)
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[uuid.UUID] = mapped_column()
