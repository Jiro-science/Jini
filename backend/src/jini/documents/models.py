"""Modèles de documents : versions en ajout seul (SPEC §6.H, D45, RG-28).

La dernière version d'un modèle fait foi ; sans version, le modèle de départ (provisoire) de
`policies.templates` s'applique. Une version n'est **validée** que si elle cite une décision du
registre (relecture juridique actée) ; sinon, le document porte « PROVISOIRE, à valider ».
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, String, Text
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.decisions.models import Decision
from jini.identity.models import User


class DocumentTemplateVersion(Base):
    __tablename__ = "document_template_versions"
    __table_args__ = (
        CheckConstraint(
            "template_key IN ('share_transfer_act', 'share_transfer_order', 'decision_minutes')",
            name="template_known",
        ),
        CheckConstraint("char_length(body) BETWEEN 20 AND 20000", name="body_length"),
        CheckConstraint("char_length(rationale) >= 3", name="rationale_required"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=sql_text("gen_random_uuid()")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    template_key: Mapped[str] = mapped_column(String(32), index=True)
    body: Mapped[str] = mapped_column(Text)
    # Version validée : décision du registre qui l'acte ; vide : provisoire.
    decision_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Decision.id))
    rationale: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
