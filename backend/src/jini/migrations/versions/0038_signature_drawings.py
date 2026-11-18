"""Signature dessinée (SPEC §6.H, visuelle seulement) : tracés normalisés, en ajout seul.

Révision : 0038
Précédente : 0037
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "signature_drawings",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("signer_id", sa.Uuid(), nullable=False),
        sa.Column("strokes", sa.Text(), nullable=False),
        sa.Column("drawn_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(strokes) <= 60000", name=op.f("ck_signature_drawings_strokes_length")
        ),
        sa.ForeignKeyConstraint(
            ["signer_id"],
            ["jini.signature_signers.id"],
            name=op.f("fk_signature_drawings_signer_id_signature_signers"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signature_drawings")),
        sa.UniqueConstraint("signer_id", name=op.f("uq_signature_drawings_signer_id")),
        schema="jini",
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signature_drawings FROM jini_app")


def downgrade() -> None:
    op.drop_table("signature_drawings", schema="jini")
