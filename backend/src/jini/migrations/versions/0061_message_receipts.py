"""Coches de lecture, « Vu par » et indicateur d'écriture au choix (SPEC §6.L, ADR-0063, #247).

Une table en ajout seul et deux colonnes facultatives : l'ancien code les ignore.

Revision ID: 0061
Revises: 0060
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0061"
down_revision: str | None = "0060"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "message_reads",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("read_from", sa.BigInteger(), nullable=False),
        sa.Column("read_until", sa.BigInteger(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("shown", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint("read_from < read_until", name=op.f("ck_message_reads_range")),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["jini.conversations.id"],
            name=op.f("fk_message_reads_conversation_id_conversations"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_message_reads_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_reads")),
        schema="jini",
    )
    op.create_index(
        "ix_message_reads_reader",
        "message_reads",
        ["conversation_id", "user_id", "read_until"],
        schema="jini",
    )
    op.create_index(
        "ix_message_reads_timed",
        "message_reads",
        ["read_at"],
        schema="jini",
        postgresql_where=sa.text("read_at IS NOT NULL"),
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_reads FROM jini_app")
    op.execute("GRANT SELECT ON TABLE jini.message_reads TO jini_purge")
    op.execute("GRANT UPDATE (read_at) ON TABLE jini.message_reads TO jini_purge")
    # Ce qui se voyait déjà, à deux et en groupe : lu, sans heure. Rien pour les canaux, qui ne le
    # disaient à personne.
    op.execute(
        "INSERT INTO jini.message_reads (conversation_id, user_id, read_from, read_until) "
        "SELECT s.conversation_id, s.user_id, max(p.hidden_until), max(s.read_until) "
        "FROM jini.conversation_states s "
        "JOIN jini.conversations c ON c.id = s.conversation_id AND c.kind IN ('direct', 'group') "
        "JOIN jini.conversation_participants p ON p.conversation_id = s.conversation_id "
        "AND p.user_id = s.user_id AND p.left_at IS NULL "
        "WHERE s.read_until > p.hidden_until AND NOT EXISTS ("
        "SELECT 1 FROM jini.messaging_preferences m "
        "WHERE m.user_id = s.user_id AND NOT m.read_receipts) "
        "GROUP BY s.conversation_id, s.user_id"
    )
    op.add_column(
        "messaging_preferences",
        sa.Column("received_until", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        schema="jini",
    )
    op.add_column(
        "messaging_preferences",
        sa.Column("show_typing", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        schema="jini",
    )


def downgrade() -> None:
    op.drop_column("messaging_preferences", "show_typing", schema="jini")
    op.drop_column("messaging_preferences", "received_until", schema="jini")
    op.drop_table("message_reads", schema="jini")
