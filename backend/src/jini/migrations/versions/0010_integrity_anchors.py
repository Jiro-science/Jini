"""Ancrages hors du serveur et demandes d'ancrage immédiat (ticket #14, ADR-0025).

Révision : 0010
Précédente : 0009

- `integrity_anchors` et `anchor_requests` : nouvelles tables en ajout seul ; le rôle applicatif
  perd UPDATE (il n'a déjà pas DELETE par les privilèges par défaut). Compatible avec le code
  précédent, qui les ignore.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "integrity_anchors",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("chain", sa.String(length=32), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("head_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("anchored_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trigger", sa.String(length=16), nullable=False),
        sa.Column("object_key", sa.String(length=255), nullable=False),
        sa.CheckConstraint(
            "trigger IN ('daily', 'immediate')", name=op.f("ck_integrity_anchors_trigger_known")
        ),
        sa.CheckConstraint("sequence >= 0", name=op.f("ck_integrity_anchors_sequence_positive")),
        sa.CheckConstraint(
            "octet_length(head_hash) = 32", name=op.f("ck_integrity_anchors_head_hash_length")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_integrity_anchors")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_integrity_anchors_run_id"),
        "integrity_anchors",
        ["run_id"],
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_integrity_anchors_anchored_at"),
        "integrity_anchors",
        ["anchored_at"],
        schema="jini",
    )
    op.create_table(
        "anchor_requests",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("reason", sa.String(length=64), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_anchor_requests")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_anchor_requests_requested_at"),
        "anchor_requests",
        ["requested_at"],
        schema="jini",
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.integrity_anchors FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.anchor_requests FROM jini_app")


def downgrade() -> None:
    op.drop_index(
        op.f("ix_jini_anchor_requests_requested_at"), table_name="anchor_requests", schema="jini"
    )
    op.drop_table("anchor_requests", schema="jini")
    op.drop_index(
        op.f("ix_jini_integrity_anchors_anchored_at"),
        table_name="integrity_anchors",
        schema="jini",
    )
    op.drop_index(
        op.f("ix_jini_integrity_anchors_run_id"), table_name="integrity_anchors", schema="jini"
    )
    op.drop_table("integrity_anchors", schema="jini")
