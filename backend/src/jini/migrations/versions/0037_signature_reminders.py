"""Signature : avis du suivi quotidien (relances, expiration), en ajout seul.

Révision : 0037
Précédente : 0036
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "signature_reminders",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("signer_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('reminder', 'expired')", name=op.f("ck_signature_reminders_kind_known")
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["jini.signature_requests.id"],
            name=op.f("fk_signature_reminders_request_id_signature_requests"),
        ),
        sa.ForeignKeyConstraint(
            ["signer_id"],
            ["jini.signature_signers.id"],
            name=op.f("fk_signature_reminders_signer_id_signature_signers"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signature_reminders")),
        sa.UniqueConstraint(
            "request_id", "signer_id", "kind", name=op.f("uq_signature_reminders_request_id")
        ),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_signature_reminders_request_id"),
        "signature_reminders",
        ["request_id"],
        unique=False,
        schema="jini",
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signature_reminders FROM jini_app")


def downgrade() -> None:
    op.drop_table("signature_reminders", schema="jini")
