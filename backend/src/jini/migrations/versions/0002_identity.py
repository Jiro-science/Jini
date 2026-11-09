"""Comptes, sessions et demandes de connexion (ticket #11) ; droits du rôle de purge (ADR-0010).

Révision : 0002
Précédente : 0001

Le rôle applicatif hérite de SELECT, INSERT, UPDATE (privilèges par défaut), jamais de DELETE.
Le rôle de purge reçoit SELECT et DELETE sur les seules tables techniques `sessions` et
`login_requests` : il ne peut rien insérer, rien modifier, et ne voit pas `users`.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("idp_subject", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("status IN ('active', 'disabled')", name=op.f("ck_users_status_known")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("idp_subject", name=op.f("uq_users_idp_subject")),
        schema="jini",
    )
    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("csrf_token", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("auth_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "amr", postgresql.ARRAY(sa.String(length=32)), server_default="{}", nullable=False
        ),
        sa.Column("id_token", sa.Text(), nullable=True),
        sa.Column("previous_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("end_reason", sa.String(length=16), nullable=True),
        sa.CheckConstraint(
            "end_reason IS NULL OR end_reason IN ('logout', 'expired', 'revoked')",
            name=op.f("ck_sessions_end_reason_known"),
        ),
        sa.CheckConstraint(
            "(ended_at IS NULL) = (end_reason IS NULL)", name=op.f("ck_sessions_ended_with_reason")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_sessions_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_sessions_token_hash")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_sessions_user_id"), "sessions", ["user_id"], unique=False, schema="jini"
    )
    op.create_table(
        "login_requests",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("state", sa.String(length=64), nullable=False),
        sa.Column("nonce", sa.String(length=64), nullable=True),
        sa.Column("code_verifier", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_login_requests")),
        sa.UniqueConstraint("state", name=op.f("uq_login_requests_state")),
        schema="jini",
    )
    op.execute("GRANT SELECT, DELETE ON TABLE jini.sessions TO jini_purge")
    op.execute("GRANT SELECT, DELETE ON TABLE jini.login_requests TO jini_purge")


def downgrade() -> None:
    op.execute("REVOKE ALL ON TABLE jini.sessions FROM jini_purge")
    op.execute("REVOKE ALL ON TABLE jini.login_requests FROM jini_purge")
    op.drop_table("login_requests", schema="jini")
    op.drop_index(op.f("ix_jini_sessions_user_id"), table_name="sessions", schema="jini")
    op.drop_table("sessions", schema="jini")
    op.drop_table("users", schema="jini")
