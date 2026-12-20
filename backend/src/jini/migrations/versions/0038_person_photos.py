"""Photo de l'organigramme (SPEC §6.A, ADR-0047) : choix de chaque personne, en ajout seul.

Révision : 0038
Précédente : 0037

Une nouvelle table. Compatible avec le code précédent (que des ajouts).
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
        "person_photos",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=True),
        sa.Column("set_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_person_photos_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_person_photos_file_id_files")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_person_photos")),
        sa.UniqueConstraint("seq", name=op.f("uq_person_photos_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_person_photos_user_id"), "person_photos", ["user_id"], schema="jini"
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.person_photos FROM jini_app")


def downgrade() -> None:
    op.drop_table("person_photos", schema="jini")
