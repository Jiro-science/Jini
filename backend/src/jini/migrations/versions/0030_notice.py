"""Lecture de la notice d'information (SPEC §11.2, D47, #23).

Révision : 0030
Précédente : 0029

Nouvelle table en ajout seul : une ligne par personne et par version de la notice.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notice_acknowledgements",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.String(length=16), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_notice_acknowledgements_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notice_acknowledgements")),
        sa.UniqueConstraint("user_id", "version", name=op.f("uq_notice_acknowledgements_user_id")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_notice_acknowledgements_user_id"),
        "notice_acknowledgements",
        ["user_id"],
        unique=False,
        schema="jini",
    )
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.notice_acknowledgements FROM jini_app"
    )


def downgrade() -> None:
    op.drop_table("notice_acknowledgements", schema="jini")
