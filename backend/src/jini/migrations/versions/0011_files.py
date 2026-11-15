"""Fichiers et liens de téléchargement temporaires (ticket #21, SPEC §4.7, RG-19).

Révision : 0011
Précédente : 0010

- `files` : nouvelle table en ajout seul ; le rôle applicatif perd UPDATE (il n'a déjà pas
  DELETE par les privilèges par défaut).
- `file_links` : jetons à usage unique (UPDATE pour marquer l'usage) ; le rôle de purge peut
  supprimer les liens expirés depuis longtemps (ADR-0010).
Compatible avec le code précédent, qui ignore ces tables.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "files",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("storage_key", sa.String(length=128), nullable=False),
        sa.Column("original_name", sa.String(length=160), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.LargeBinary(length=32), nullable=False),
        sa.Column(
            "confidentiality", sa.String(length=16), server_default="confidential", nullable=False
        ),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('pdf', 'jpeg', 'png', 'heic', 'docx', 'xlsx')",
            name=op.f("ck_files_kind_known"),
        ),
        sa.CheckConstraint("size_bytes > 0", name=op.f("ck_files_size_positive")),
        sa.CheckConstraint(
            "confidentiality IN ('confidential')", name=op.f("ck_files_confidentiality_known")
        ),
        sa.CheckConstraint("octet_length(sha256) = 32", name=op.f("ck_files_sha256_length")),
        sa.ForeignKeyConstraint(
            ["uploaded_by"], ["jini.users.id"], name=op.f("fk_files_uploaded_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_files")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_files_storage_key")),
        schema="jini",
    )
    op.create_index(op.f("ix_jini_files_uploaded_by"), "files", ["uploaded_by"], schema="jini")
    op.create_table(
        "file_links",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_file_links_file_id_files")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_file_links_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_file_links")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_file_links_token_hash")),
        schema="jini",
    )
    op.create_index(op.f("ix_jini_file_links_file_id"), "file_links", ["file_id"], schema="jini")
    op.create_index(
        op.f("ix_jini_file_links_expires_at"), "file_links", ["expires_at"], schema="jini"
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.files FROM jini_app")
    op.execute("GRANT SELECT, DELETE ON TABLE jini.file_links TO jini_purge")


def downgrade() -> None:
    op.execute("REVOKE ALL ON TABLE jini.file_links FROM jini_purge")
    op.drop_index(op.f("ix_jini_file_links_expires_at"), table_name="file_links", schema="jini")
    op.drop_index(op.f("ix_jini_file_links_file_id"), table_name="file_links", schema="jini")
    op.drop_table("file_links", schema="jini")
    op.drop_index(op.f("ix_jini_files_uploaded_by"), table_name="files", schema="jini")
    op.drop_table("files", schema="jini")
