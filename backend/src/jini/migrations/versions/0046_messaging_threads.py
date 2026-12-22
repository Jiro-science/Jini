"""Messagerie, étape C (#193) : fils de discussion d'un canal et sondage rapide.

Ajouts seulement. La version précédente du code montrerait les réponses d'un fil dans son canal,
sans rien perdre ni rien ouvrir à d'autres personnes.

Revision ID: 0046
Revises: 0045
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("thread_id", sa.Uuid()), schema="jini")
    op.create_foreign_key(
        op.f("fk_messages_thread_id_messages"),
        "messages",
        "messages",
        ["thread_id"],
        ["id"],
        source_schema="jini",
        referent_schema="jini",
    )
    op.create_index(
        "ix_messages_thread_seq",
        "messages",
        ["thread_id", "seq"],
        schema="jini",
        postgresql_where=sa.text("thread_id IS NOT NULL"),
    )
    op.create_table(
        "message_thread_states",
        sa.Column("root_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("read_until", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.ForeignKeyConstraint(
            ["root_id"],
            ["jini.messages.id"],
            name=op.f("fk_message_thread_states_root_id_messages"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_message_thread_states_user_id_users")
        ),
        sa.PrimaryKeyConstraint("root_id", "user_id", name=op.f("pk_message_thread_states")),
        schema="jini",
    )
    op.create_table(
        "message_polls",
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["message_id"], ["jini.messages.id"], name=op.f("fk_message_polls_message_id_messages")
        ),
        sa.PrimaryKeyConstraint("message_id", name=op.f("pk_message_polls")),
        schema="jini",
    )
    op.create_table(
        "message_poll_options",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.LargeBinary()),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["jini.message_polls.message_id"],
            name=op.f("fk_message_poll_options_message_id_message_polls"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_poll_options")),
        sa.UniqueConstraint("message_id", "id", name=op.f("uq_message_poll_options_message_id")),
        schema="jini",
    )
    op.create_table(
        "message_poll_votes",
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("option_id", sa.Uuid(), nullable=False),
        sa.Column("voted_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["message_id", "option_id"],
            ["jini.message_poll_options.message_id", "jini.message_poll_options.id"],
            name=op.f("option_of_the_poll"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_message_poll_votes_user_id_users")
        ),
        sa.PrimaryKeyConstraint("message_id", "user_id", name=op.f("pk_message_poll_votes")),
        schema="jini",
    )

    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_thread_states FROM jini_app")
    op.execute("GRANT UPDATE (read_until) ON TABLE jini.message_thread_states TO jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_polls FROM jini_app")
    op.execute("GRANT UPDATE (closed_at) ON TABLE jini.message_polls TO jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_poll_options FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_poll_votes FROM jini_app")
    op.execute("GRANT UPDATE (option_id, voted_at) ON TABLE jini.message_poll_votes TO jini_app")
    # Le rôle de purge vide les choix d'un sondage dont le message est effacé.
    op.execute("GRANT SELECT ON TABLE jini.message_poll_options TO jini_purge")
    op.execute("GRANT UPDATE (label) ON TABLE jini.message_poll_options TO jini_purge")


def downgrade() -> None:
    op.drop_table("message_poll_votes", schema="jini")
    op.drop_table("message_poll_options", schema="jini")
    op.drop_table("message_polls", schema="jini")
    op.drop_table("message_thread_states", schema="jini")
    op.drop_index("ix_messages_thread_seq", table_name="messages", schema="jini")
    op.drop_constraint(
        op.f("fk_messages_thread_id_messages"), "messages", schema="jini", type_="foreignkey"
    )
    op.drop_column("messages", "thread_id", schema="jini")
