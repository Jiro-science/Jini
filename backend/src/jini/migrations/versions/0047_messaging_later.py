"""Messagerie, étape E (#195) : envoyer plus tard et « me le rappeler ».

Ajouts seulement : la version précédente du code ignore ces tables.

Revision ID: 0047
Revises: 0046
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "scheduled_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid()),
        sa.Column("body", sa.LargeBinary()),
        sa.Column("priority", sa.String(16), server_default=sa.text("'normal'"), nullable=False),
        sa.Column("send_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(16), server_default=sa.text("'waiting'"), nullable=False),
        sa.Column("settled_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "state IN ('waiting', 'sent', 'late', 'refused', 'cancelled')",
            name=op.f("ck_scheduled_messages_state_known"),
        ),
        sa.CheckConstraint(
            "(body IS NULL) = (state IN ('sent', 'cancelled'))",
            name=op.f("ck_scheduled_messages_body_until_settled"),
        ),
        sa.CheckConstraint(
            "(settled_at IS NULL) = (state = 'waiting')",
            name=op.f("ck_scheduled_messages_settled_once"),
        ),
        sa.CheckConstraint(
            "priority IN ('normal', 'important', 'urgent')",
            name=op.f("ck_scheduled_messages_priority_known"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["jini.conversations.id"],
            name=op.f("fk_scheduled_messages_conversation_id_conversations"),
        ),
        sa.ForeignKeyConstraint(
            ["author_id"], ["jini.users.id"], name=op.f("fk_scheduled_messages_author_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["thread_id"],
            ["jini.messages.id"],
            name=op.f("fk_scheduled_messages_thread_id_messages"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scheduled_messages")),
        schema="jini",
    )
    op.create_index(
        "ix_scheduled_messages_waiting",
        "scheduled_messages",
        ["send_at"],
        schema="jini",
        postgresql_where=sa.text("state = 'waiting'"),
    )
    op.create_index(
        "ix_scheduled_messages_author", "scheduled_messages", ["author_id"], schema="jini"
    )
    op.create_table(
        "message_reminders",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("remind_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(16), server_default=sa.text("'waiting'"), nullable=False),
        sa.CheckConstraint(
            "state IN ('waiting', 'due', 'done')", name=op.f("ck_message_reminders_state_known")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_message_reminders_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["jini.messages.id"],
            name=op.f("fk_message_reminders_message_id_messages"),
        ),
        sa.PrimaryKeyConstraint("user_id", "message_id", name=op.f("pk_message_reminders")),
        schema="jini",
    )
    op.create_index(
        "ix_message_reminders_waiting",
        "message_reminders",
        ["remind_at"],
        schema="jini",
        postgresql_where=sa.text("state = 'waiting'"),
    )

    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.scheduled_messages FROM jini_app")
    op.execute(
        "GRANT UPDATE (body, priority, send_at, state, settled_at) "
        "ON TABLE jini.scheduled_messages TO jini_app"
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_reminders FROM jini_app")
    op.execute("GRANT UPDATE (remind_at, state) ON TABLE jini.message_reminders TO jini_app")
    # Le rôle de purge vide un texte resté sans décision.
    op.execute("GRANT SELECT ON TABLE jini.scheduled_messages TO jini_purge")
    op.execute("GRANT UPDATE (body, state) ON TABLE jini.scheduled_messages TO jini_purge")


def downgrade() -> None:
    op.drop_table("message_reminders", schema="jini")
    op.drop_table("scheduled_messages", schema="jini")
