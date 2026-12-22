"""Tâches sur un document du coffre-fort (SPEC §6.H « Actions assignées », #169).

Révision : 0041
Précédente : 0040

Quatre nouvelles tables en ajout seul : demandes de lecture, personnes concernées,
confirmations « J'ai lu » et relances envoyées. Compatible avec le code précédent (que des
ajouts) ; le retour arrière supprime ces tables seulement.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "vault_reading_requests",
    "vault_reading_targets",
    "vault_reading_confirmations",
    "vault_reading_notices",
)


def upgrade() -> None:
    op.create_table(
        "vault_reading_requests",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('procedure', 'information')",
            name=op.f("ck_vault_reading_requests_kind_known"),
        ),
        sa.CheckConstraint(
            "message IS NULL OR char_length(message) <= 500",
            name=op.f("ck_vault_reading_requests_message_short"),
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["jini.vault_documents.id"],
            name=op.f("fk_vault_reading_requests_document_id_vault_documents"),
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["jini.users.id"],
            name=op.f("fk_vault_reading_requests_requested_by_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vault_reading_requests")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_vault_reading_requests_document_id"),
        "vault_reading_requests",
        ["document_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "vault_reading_notices",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('remind', 'overdue')", name=op.f("ck_vault_reading_notices_kind_known")
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["jini.vault_reading_requests.id"],
            name=op.f("fk_vault_reading_notices_request_id_vault_reading_requests"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_vault_reading_notices_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vault_reading_notices")),
        sa.UniqueConstraint(
            "request_id", "user_id", "kind", name=op.f("uq_vault_reading_notices_request_id")
        ),
        schema="jini",
    )
    op.create_table(
        "vault_reading_targets",
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["jini.vault_reading_requests.id"],
            name=op.f("fk_vault_reading_targets_request_id_vault_reading_requests"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_vault_reading_targets_user_id_users")
        ),
        sa.PrimaryKeyConstraint("request_id", "user_id", name=op.f("pk_vault_reading_targets")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_vault_reading_targets_user_id"),
        "vault_reading_targets",
        ["user_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "vault_reading_confirmations",
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["request_id", "user_id"],
            ["jini.vault_reading_targets.request_id", "jini.vault_reading_targets.user_id"],
            name=op.f("fk_vault_reading_confirmations_request_id_vault_reading_targets"),
        ),
        sa.PrimaryKeyConstraint(
            "request_id", "user_id", name=op.f("pk_vault_reading_confirmations")
        ),
        schema="jini",
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.vault_reading_requests FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.vault_reading_targets FROM jini_app")
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.vault_reading_confirmations FROM jini_app"
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.vault_reading_notices FROM jini_app")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table, schema="jini")
