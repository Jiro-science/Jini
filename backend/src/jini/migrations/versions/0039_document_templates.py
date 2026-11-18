"""Modèles de documents remplis par Jini (SPEC §6.H, D45, RG-28) : versions en ajout seul.

Révision : 0039
Précédente : 0038
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "document_template_versions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("template_key", sa.String(length=32), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "template_key IN ('share_transfer_act', 'share_transfer_order', 'decision_minutes')",
            name=op.f("ck_document_template_versions_template_known"),
        ),
        sa.CheckConstraint(
            "char_length(body) BETWEEN 20 AND 20000",
            name=op.f("ck_document_template_versions_body_length"),
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3",
            name=op.f("ck_document_template_versions_rationale_required"),
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_document_template_versions_decision_id_decisions"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["jini.users.id"],
            name=op.f("fk_document_template_versions_created_by_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_template_versions")),
        sa.UniqueConstraint("seq", name=op.f("uq_document_template_versions_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_document_template_versions_template_key"),
        "document_template_versions",
        ["template_key"],
        unique=False,
        schema="jini",
    )
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.document_template_versions FROM jini_app"
    )


def downgrade() -> None:
    op.drop_table("document_template_versions", schema="jini")
