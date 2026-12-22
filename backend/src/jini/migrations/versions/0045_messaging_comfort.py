"""Messagerie, étape B (#192) : priorité, carte et transfert d'un message, messages enregistrés,
statut personnalisé.

Ajouts seulement : la version précédente du code continue de fonctionner. L'application écrit ces
colonnes à l'envoi et ne les change plus (droits par colonne de 0044).

Revision ID: 0045
Revises: 0044
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column("priority", sa.String(16), server_default=sa.text("'normal'"), nullable=False),
        schema="jini",
    )
    op.add_column("messages", sa.Column("card_kind", sa.String(16)), schema="jini")
    op.add_column("messages", sa.Column("card_id", sa.Uuid()), schema="jini")
    op.add_column("messages", sa.Column("forwarded_from", sa.Uuid()), schema="jini")
    op.create_foreign_key(
        op.f("fk_messages_forwarded_from_messages"),
        "messages",
        "messages",
        ["forwarded_from"],
        ["id"],
        source_schema="jini",
        referent_schema="jini",
    )
    op.create_check_constraint(
        op.f("ck_messages_priority_known"),
        "messages",
        "priority IN ('normal', 'important', 'urgent')",
        schema="jini",
    )
    op.create_check_constraint(
        op.f("ck_messages_card_known"),
        "messages",
        "card_kind IN ('expense', 'document', 'objective')",
        schema="jini",
    )
    op.create_check_constraint(
        op.f("ck_messages_card_complete"),
        "messages",
        "(card_kind IS NULL) = (card_id IS NULL)",
        schema="jini",
    )
    op.create_table(
        "saved_messages",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["message_id"], ["jini.messages.id"], name=op.f("fk_saved_messages_message_id_messages")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_saved_messages_user_id_users")
        ),
        sa.PrimaryKeyConstraint("user_id", "message_id", name=op.f("pk_saved_messages")),
        schema="jini",
    )
    op.add_column("messaging_preferences", sa.Column("status", sa.LargeBinary()), schema="jini")
    op.add_column(
        "messaging_preferences",
        sa.Column("status_until", sa.DateTime(timezone=True)),
        schema="jini",
    )
    op.create_check_constraint(
        op.f("ck_messaging_preferences_status_ends"),
        "messaging_preferences",
        "(status IS NULL) = (status_until IS NULL)",
        schema="jini",
    )

    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.saved_messages FROM jini_app")
    op.execute("GRANT UPDATE (active, saved_at) ON TABLE jini.saved_messages TO jini_app")
    # Le rôle de purge oublie la carte d'un message effacé et un statut terminé.
    op.execute("GRANT UPDATE (card_kind, card_id) ON TABLE jini.messages TO jini_purge")
    op.execute("GRANT SELECT ON TABLE jini.messaging_preferences TO jini_purge")
    op.execute(
        "GRANT UPDATE (status, status_until) ON TABLE jini.messaging_preferences TO jini_purge"
    )


def downgrade() -> None:
    op.execute("REVOKE ALL ON TABLE jini.messaging_preferences FROM jini_purge")
    op.drop_constraint(
        op.f("ck_messaging_preferences_status_ends"),
        "messaging_preferences",
        schema="jini",
        type_="check",
    )
    op.drop_column("messaging_preferences", "status_until", schema="jini")
    op.drop_column("messaging_preferences", "status", schema="jini")
    op.drop_table("saved_messages", schema="jini")
    for constraint in ("card_complete", "card_known", "priority_known"):
        op.drop_constraint(
            op.f(f"ck_messages_{constraint}"), "messages", schema="jini", type_="check"
        )
    op.drop_constraint(
        op.f("fk_messages_forwarded_from_messages"), "messages", schema="jini", type_="foreignkey"
    )
    op.drop_column("messages", "forwarded_from", schema="jini")
    op.drop_column("messages", "card_id", schema="jini")
    op.drop_column("messages", "card_kind", schema="jini")
    op.drop_column("messages", "priority", schema="jini")
