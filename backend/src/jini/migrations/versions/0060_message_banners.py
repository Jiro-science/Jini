"""Bandeaux de la messagerie (RG-55, ADR-0060, #242).

Une colonne facultative et un index : aucune donnée ne change. L'ancien code l'ignore et montre un
bandeau comme un message épinglé ; il en est de même après un retour arrière.

Revision ID: 0060
Revises: 0059
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0060"
down_revision: str | None = "0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("banner", sa.String(8), nullable=True), schema="jini")
    op.create_check_constraint(
        op.f("ck_messages_banner_known"), "messages", "banner IN ('shown', 'past')", schema="jini"
    )
    op.create_index(
        "uq_messages_banner",
        "messages",
        ["conversation_id"],
        unique=True,
        schema="jini",
        postgresql_where=sa.text("banner = 'shown'"),
    )
    # Le rôle applicatif ne modifie que des colonnes nommées de cette table.
    op.execute("GRANT UPDATE (banner) ON jini.messages TO jini_app")


def downgrade() -> None:
    op.drop_index("uq_messages_banner", table_name="messages", schema="jini")
    op.drop_constraint(op.f("ck_messages_banner_known"), "messages", schema="jini", type_="check")
    op.drop_column("messages", "banner", schema="jini")
