"""Coffre-fort documentaire (SPEC §6.F, lot 6).

Révision : 0031
Précédente : 0030

Deux nouvelles tables en ajout seul : les documents (une nouvelle version en remplace une autre,
rien ne s'efface) et les avis d'échéance déjà envoyés.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "vault_documents",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("confidentiality", sa.String(length=32), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("replaces_id", sa.Uuid(), nullable=True),
        sa.Column("added_by", sa.Uuid(), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "category <> 'official_id' OR confidentiality = 'founders'",
            name=op.f("ck_vault_documents_identity_restricted"),
        ),
        sa.CheckConstraint(
            "category IN ('statutes', 'shareholders_agreement', 'rccm', 'contract', "
            "'insurance', 'official_id', 'other')",
            name=op.f("ck_vault_documents_category_known"),
        ),
        sa.CheckConstraint(
            "confidentiality IN ('all', 'management_and_shareholders', 'management', 'founders')",
            name=op.f("ck_vault_documents_confidentiality_known"),
        ),
        sa.CheckConstraint(
            "char_length(title) BETWEEN 2 AND 160", name=op.f("ck_vault_documents_title_length")
        ),
        sa.ForeignKeyConstraint(
            ["added_by"], ["jini.users.id"], name=op.f("fk_vault_documents_added_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_vault_documents_file_id_files")
        ),
        sa.ForeignKeyConstraint(
            ["replaces_id"],
            ["jini.vault_documents.id"],
            name=op.f("fk_vault_documents_replaces_id_vault_documents"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vault_documents")),
        sa.UniqueConstraint("file_id", name=op.f("uq_vault_documents_file_id")),
        sa.UniqueConstraint("replaces_id", name=op.f("uq_vault_documents_replaces_id")),
        schema="jini",
    )
    op.create_table(
        "vault_expiry_notices",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('expiring', 'expired')", name=op.f("ck_vault_expiry_notices_kind_known")
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["jini.vault_documents.id"],
            name=op.f("fk_vault_expiry_notices_document_id_vault_documents"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vault_expiry_notices")),
        sa.UniqueConstraint(
            "document_id", "kind", name=op.f("uq_vault_expiry_notices_document_id")
        ),
        schema="jini",
    )

    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.vault_documents FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.vault_expiry_notices FROM jini_app")


def downgrade() -> None:
    op.drop_table("vault_expiry_notices", schema="jini")
    op.drop_table("vault_documents", schema="jini")
