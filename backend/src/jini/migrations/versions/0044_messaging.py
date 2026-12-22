"""Messagerie interne (SPEC §6.L, ADR-0053, #191).

Révision : 0044
Précédente : 0043

Que des tables nouvelles : compatible avec le code précédent ; le retour arrière ne supprime
qu'elles. Droits au plus juste :
- le rôle applicatif ne modifie que les colonnes utiles, et ne peut pas effacer un texte
  (la contrainte lie `body` vide à `erased_at`, qu'il ne peut pas écrire) ;
- le rôle de purge ne peut que vider un contenu, jamais supprimer une ligne.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "message_teams",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=80), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(kind = 'department') = (department_id IS NOT NULL)",
            name=op.f("ck_message_teams_department_when_needed"),
        ),
        sa.CheckConstraint(
            "(kind = 'shared') = (name IS NOT NULL)", name=op.f("ck_message_teams_name_when_shared")
        ),
        sa.CheckConstraint(
            "kind IN ('company', 'department', 'shared')", name=op.f("ck_message_teams_kind_known")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_message_teams_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["jini.departments.id"],
            name=op.f("fk_message_teams_department_id_departments"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_teams")),
        sa.UniqueConstraint("department_id", name=op.f("uq_message_teams_department_id")),
        schema="jini",
    )
    op.create_index(
        "uq_message_teams_company",
        "message_teams",
        ["kind"],
        unique=True,
        schema="jini",
        postgresql_where=sa.text("kind = 'company'"),
    )
    op.create_table(
        "messaging_preferences",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("read_receipts", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_messaging_preferences_user_id_users")
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_messaging_preferences")),
        schema="jini",
    )
    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("public_key", sa.LargeBinary(), nullable=False),
        sa.Column("auth_secret", sa.LargeBinary(), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_push_subscriptions_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_push_subscriptions")),
        sa.UniqueConstraint("endpoint", name=op.f("uq_push_subscriptions_endpoint")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_push_subscriptions_user_id"),
        "push_subscriptions",
        ["user_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=True),
        sa.Column("team_id", sa.Uuid(), nullable=True),
        sa.Column("general", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("direct_key", sa.String(length=73), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(kind = 'channel') = (team_id IS NOT NULL)",
            name=op.f("ck_conversations_team_of_a_channel"),
        ),
        sa.CheckConstraint(
            "(kind = 'direct') = (direct_key IS NOT NULL)",
            name=op.f("ck_conversations_key_of_a_direct"),
        ),
        sa.CheckConstraint(
            "(kind = 'direct') = (name IS NULL)", name=op.f("ck_conversations_name_unless_direct")
        ),
        sa.CheckConstraint(
            "kind IN ('direct', 'group', 'channel')", name=op.f("ck_conversations_kind_known")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_conversations_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["jini.message_teams.id"],
            name=op.f("fk_conversations_team_id_message_teams"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
        sa.UniqueConstraint("direct_key", name=op.f("uq_conversations_direct_key")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_conversations_team_id"),
        "conversations",
        ["team_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        "uq_conversations_general",
        "conversations",
        ["team_id"],
        unique=True,
        schema="jini",
        postgresql_where=sa.text("general"),
    )
    op.create_table(
        "message_team_members",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("added_by", sa.Uuid(), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["added_by"], ["jini.users.id"], name=op.f("fk_message_team_members_added_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["jini.message_teams.id"],
            name=op.f("fk_message_team_members_team_id_message_teams"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_message_team_members_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_team_members")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_message_team_members_user_id"),
        "message_team_members",
        ["user_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        "uq_message_team_members_present",
        "message_team_members",
        ["team_id", "user_id"],
        unique=True,
        schema="jini",
        postgresql_where=sa.text("removed_at IS NULL"),
    )
    op.create_table(
        "conversation_participants",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("added_by", sa.Uuid(), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hidden_until", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["added_by"],
            ["jini.users.id"],
            name=op.f("fk_conversation_participants_added_by_users"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["jini.conversations.id"],
            name=op.f("fk_conversation_participants_conversation_id_conversations"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_conversation_participants_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversation_participants")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_conversation_participants_user_id"),
        "conversation_participants",
        ["user_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        "uq_conversation_participants_present",
        "conversation_participants",
        ["conversation_id", "user_id"],
        unique=True,
        schema="jini",
        postgresql_where=sa.text("left_at IS NULL"),
    )
    op.create_table(
        "conversation_states",
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("read_until", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("muted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("pinned", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("unread", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["jini.conversations.id"],
            name=op.f("fk_conversation_states_conversation_id_conversations"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_conversation_states_user_id_users")
        ),
        sa.PrimaryKeyConstraint("conversation_id", "user_id", name=op.f("pk_conversation_states")),
        schema="jini",
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("body", sa.LargeBinary(), nullable=True),
        sa.Column("reply_to", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("erased_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pinned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pinned_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint("kind IN ('text', 'file')", name=op.f("ck_messages_kind_known")),
        sa.CheckConstraint(
            "(body IS NULL) = (erased_at IS NOT NULL)", name=op.f("ck_messages_erased_without_body")
        ),
        sa.CheckConstraint(
            "(pinned_at IS NULL) = (pinned_by IS NULL)", name=op.f("ck_messages_pinned_by_someone")
        ),
        sa.ForeignKeyConstraint(
            ["author_id"], ["jini.users.id"], name=op.f("fk_messages_author_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["jini.conversations.id"],
            name=op.f("fk_messages_conversation_id_conversations"),
        ),
        sa.ForeignKeyConstraint(
            ["pinned_by"], ["jini.users.id"], name=op.f("fk_messages_pinned_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["reply_to"], ["jini.messages.id"], name=op.f("fk_messages_reply_to_messages")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
        sa.UniqueConstraint("seq", name=op.f("uq_messages_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_messages_deleted_at"), "messages", ["deleted_at"], unique=False, schema="jini"
    )
    op.create_index(
        "ix_messages_conversation_seq",
        "messages",
        ["conversation_id", "seq"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "message_attachments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=True),
        sa.Column("storage_key", sa.String(length=128), nullable=False),
        sa.Column("file_key", sa.LargeBinary(), nullable=True),
        sa.Column("name", sa.LargeBinary(), nullable=True),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("erased_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "kind IN ('pdf', 'jpeg', 'png', 'heic', 'docx', 'xlsx')",
            name=op.f("ck_message_attachments_kind_known"),
        ),
        sa.CheckConstraint(
            "(erased_at IS NULL) = (file_key IS NOT NULL) AND (erased_at IS NULL) = (name IS "
            "NOT NULL)",
            name=op.f("ck_message_attachments_erased_without_key"),
        ),
        sa.CheckConstraint("size_bytes > 0", name=op.f("ck_message_attachments_size_positive")),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["jini.messages.id"],
            name=op.f("fk_message_attachments_message_id_messages"),
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"],
            ["jini.users.id"],
            name=op.f("fk_message_attachments_uploaded_by_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_attachments")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_message_attachments_storage_key")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_message_attachments_message_id"),
        "message_attachments",
        ["message_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "message_mentions",
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["jini.messages.id"],
            name=op.f("fk_message_mentions_message_id_messages"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_message_mentions_user_id_users")
        ),
        sa.PrimaryKeyConstraint("message_id", "user_id", name=op.f("pk_message_mentions")),
        schema="jini",
    )
    op.create_table(
        "message_reactions",
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("reaction", sa.String(length=16), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint(
            "reaction IN ('like', 'heart', 'laugh', 'surprise', 'sad', 'thanks', 'done', 'seen')",
            name=op.f("ck_message_reactions_reaction_known"),
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["jini.messages.id"],
            name=op.f("fk_message_reactions_message_id_messages"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_message_reactions_user_id_users")
        ),
        sa.PrimaryKeyConstraint(
            "message_id", "user_id", "reaction", name=op.f("pk_message_reactions")
        ),
        schema="jini",
    )
    op.create_table(
        "message_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("reporter_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.LargeBinary(), nullable=False),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.Uuid(), nullable=True),
        sa.Column("outcome", sa.LargeBinary(), nullable=True),
        sa.CheckConstraint(
            "(closed_at IS NULL) = (closed_by IS NULL)",
            name=op.f("ck_message_reports_closed_by_someone"),
        ),
        sa.CheckConstraint(
            "(closed_at IS NULL) = (outcome IS NULL)",
            name=op.f("ck_message_reports_closed_with_outcome"),
        ),
        sa.ForeignKeyConstraint(
            ["closed_by"], ["jini.users.id"], name=op.f("fk_message_reports_closed_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["jini.messages.id"],
            name=op.f("fk_message_reports_message_id_messages"),
        ),
        sa.ForeignKeyConstraint(
            ["reporter_id"], ["jini.users.id"], name=op.f("fk_message_reports_reporter_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_reports")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_message_reports_message_id"),
        "message_reports",
        ["message_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "message_versions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.LargeBinary(), nullable=True),
        sa.Column("replaced_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("erased_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["jini.messages.id"],
            name=op.f("fk_message_versions_message_id_messages"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_versions")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_message_versions_message_id"),
        "message_versions",
        ["message_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_message_versions_replaced_at"),
        "message_versions",
        ["replaced_at"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "message_report_items",
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["jini.messages.id"],
            name=op.f("fk_message_report_items_message_id_messages"),
        ),
        sa.ForeignKeyConstraint(
            ["report_id"],
            ["jini.message_reports.id"],
            name=op.f("fk_message_report_items_report_id_message_reports"),
        ),
        sa.PrimaryKeyConstraint("report_id", "message_id", name=op.f("pk_message_report_items")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_message_report_items_message_id"),
        "message_report_items",
        ["message_id"],
        unique=False,
        schema="jini",
    )

    # Droits par colonne : l'application corrige et cache, sans réécrire l'auteur, la conversation
    # ni la date ; le rôle de purge vide un contenu, sans jamais supprimer une ligne.
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_teams FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_team_members FROM jini_app")
    op.execute("GRANT UPDATE (removed_at) ON TABLE jini.message_team_members TO jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.conversations FROM jini_app")
    op.execute("GRANT UPDATE (name) ON TABLE jini.conversations TO jini_app")
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.conversation_participants FROM jini_app"
    )
    op.execute("GRANT UPDATE (left_at) ON TABLE jini.conversation_participants TO jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.messages FROM jini_app")
    op.execute(
        "GRANT UPDATE (body, edited_at, deleted_at, pinned_at, pinned_by) ON TABLE "
        "jini.messages TO jini_app"
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_versions FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_attachments FROM jini_app")
    op.execute("GRANT UPDATE (message_id) ON TABLE jini.message_attachments TO jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_mentions FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_reports FROM jini_app")
    op.execute(
        "GRANT UPDATE (closed_at, closed_by, outcome) ON TABLE jini.message_reports TO jini_app"
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_report_items FROM jini_app")
    op.execute("GRANT SELECT ON TABLE jini.messages TO jini_purge")
    op.execute("GRANT UPDATE (body, erased_at) ON TABLE jini.messages TO jini_purge")
    op.execute("GRANT SELECT ON TABLE jini.message_versions TO jini_purge")
    op.execute("GRANT UPDATE (body, erased_at) ON TABLE jini.message_versions TO jini_purge")
    op.execute("GRANT SELECT ON TABLE jini.message_attachments TO jini_purge")
    op.execute(
        "GRANT UPDATE (file_key, name, erased_at) ON TABLE jini.message_attachments TO jini_purge"
    )
    op.execute("GRANT SELECT ON TABLE jini.message_reports TO jini_purge")
    op.execute("GRANT SELECT ON TABLE jini.message_report_items TO jini_purge")


def downgrade() -> None:
    op.drop_index(
        op.f("ix_jini_message_report_items_message_id"),
        table_name="message_report_items",
        schema="jini",
    )
    op.drop_table("message_report_items", schema="jini")
    op.drop_index(
        op.f("ix_jini_message_versions_replaced_at"), table_name="message_versions", schema="jini"
    )
    op.drop_index(
        op.f("ix_jini_message_versions_message_id"), table_name="message_versions", schema="jini"
    )
    op.drop_table("message_versions", schema="jini")
    op.drop_index(
        op.f("ix_jini_message_reports_message_id"), table_name="message_reports", schema="jini"
    )
    op.drop_table("message_reports", schema="jini")
    op.drop_table("message_reactions", schema="jini")
    op.drop_table("message_mentions", schema="jini")
    op.drop_index(
        op.f("ix_jini_message_attachments_message_id"),
        table_name="message_attachments",
        schema="jini",
    )
    op.drop_table("message_attachments", schema="jini")
    op.drop_index("ix_messages_conversation_seq", table_name="messages", schema="jini")
    op.drop_index(op.f("ix_jini_messages_deleted_at"), table_name="messages", schema="jini")
    op.drop_table("messages", schema="jini")
    op.drop_table("conversation_states", schema="jini")
    op.drop_index(
        "uq_conversation_participants_present",
        table_name="conversation_participants",
        schema="jini",
        postgresql_where=sa.text("left_at IS NULL"),
    )
    op.drop_index(
        op.f("ix_jini_conversation_participants_user_id"),
        table_name="conversation_participants",
        schema="jini",
    )
    op.drop_table("conversation_participants", schema="jini")
    op.drop_index(
        "uq_message_team_members_present",
        table_name="message_team_members",
        schema="jini",
        postgresql_where=sa.text("removed_at IS NULL"),
    )
    op.drop_index(
        op.f("ix_jini_message_team_members_user_id"),
        table_name="message_team_members",
        schema="jini",
    )
    op.drop_table("message_team_members", schema="jini")
    op.drop_index(
        "uq_conversations_general",
        table_name="conversations",
        schema="jini",
        postgresql_where=sa.text("general"),
    )
    op.drop_index(op.f("ix_jini_conversations_team_id"), table_name="conversations", schema="jini")
    op.drop_table("conversations", schema="jini")
    op.drop_index(
        op.f("ix_jini_push_subscriptions_user_id"), table_name="push_subscriptions", schema="jini"
    )
    op.drop_table("push_subscriptions", schema="jini")
    op.drop_table("messaging_preferences", schema="jini")
    op.drop_index(
        "uq_message_teams_company",
        table_name="message_teams",
        schema="jini",
        postgresql_where=sa.text("kind = 'company'"),
    )
    op.drop_table("message_teams", schema="jini")
