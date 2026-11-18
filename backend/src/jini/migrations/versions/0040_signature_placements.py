"""Signature : emplacements des champs et des signatures sur les pages du PDF, en ajout seul.

Révision : 0040
Précédente : 0039
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "signature_placements",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("signer_id", sa.Uuid(), nullable=False),
        sa.Column("field_id", sa.Uuid(), nullable=True),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("x", sa.Numeric(5, 4), nullable=False),
        sa.Column("y", sa.Numeric(5, 4), nullable=False),
        sa.Column("width", sa.Numeric(5, 4), nullable=False),
        sa.Column("height", sa.Numeric(5, 4), nullable=False),
        sa.CheckConstraint("page >= 0", name=op.f("ck_signature_placements_page_positive")),
        sa.CheckConstraint(
            "x >= 0 AND y >= 0 AND width > 0 AND height > 0 AND x + width <= 1 AND y + height <= 1",
            name=op.f("ck_signature_placements_inside_page"),
        ),
        sa.ForeignKeyConstraint(
            ["signer_id"],
            ["jini.signature_signers.id"],
            name=op.f("fk_signature_placements_signer_id_signature_signers"),
        ),
        sa.ForeignKeyConstraint(
            ["field_id"],
            ["jini.signature_fields.id"],
            name=op.f("fk_signature_placements_field_id_signature_fields"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signature_placements")),
        sa.UniqueConstraint(
            "signer_id", "field_id", name=op.f("uq_signature_placements_signer_id")
        ),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_signature_placements_signer_id"),
        "signature_placements",
        ["signer_id"],
        unique=False,
        schema="jini",
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signature_placements FROM jini_app")


def downgrade() -> None:
    op.drop_table("signature_placements", schema="jini")
