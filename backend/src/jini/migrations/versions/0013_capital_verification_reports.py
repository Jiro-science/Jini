"""Vérification des lignes du capital et signalements (#86, SPEC §4.4, §5.2, §5.6).

Révision : 0013
Précédente : 0012

Quatre nouvelles tables en ajout seul : le rôle applicatif perd UPDATE (il n'a déjà pas DELETE).
Compatible avec le code précédent, qui les ignore.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reports",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("object_type", sa.String(length=32), nullable=False),
        sa.Column("object_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("handler_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('dispute', 'error', 'omission')", name=op.f("ck_reports_kind_known")
        ),
        sa.CheckConstraint(
            "object_type IN ('capital_movement')", name=op.f("ck_reports_object_type_known")
        ),
        sa.CheckConstraint(
            "char_length(reason) BETWEEN 3 AND 1000", name=op.f("ck_reports_reason_length")
        ),
        sa.ForeignKeyConstraint(
            ["author_id"], ["jini.users.id"], name=op.f("fk_reports_author_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["handler_id"], ["jini.users.id"], name=op.f("fk_reports_handler_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reports")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_reports_handler_id"), "reports", ["handler_id"], unique=False, schema="jini"
    )
    op.create_index(
        op.f("ix_jini_reports_object_id"), "reports", ["object_id"], unique=False, schema="jini"
    )
    op.create_table(
        "report_changes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status = 'under_review' OR char_length(reason) >= 3",
            name=op.f("ck_report_changes_reason_to_close"),
        ),
        sa.CheckConstraint(
            "status IN ('under_review', 'resolved', 'rejected')",
            name=op.f("ck_report_changes_status_known"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_report_changes_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["report_id"], ["jini.reports.id"], name=op.f("fk_report_changes_report_id_reports")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_report_changes")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_report_changes_report_id"),
        "report_changes",
        ["report_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "report_messages",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(body) BETWEEN 1 AND 2000", name=op.f("ck_report_messages_body_length")
        ),
        sa.ForeignKeyConstraint(
            ["author_id"], ["jini.users.id"], name=op.f("fk_report_messages_author_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["report_id"], ["jini.reports.id"], name=op.f("fk_report_messages_report_id_reports")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_report_messages")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_report_messages_report_id"),
        "report_messages",
        ["report_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "capital_line_verifications",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("movement_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["movement_id"],
            ["jini.capital_movements.id"],
            name=op.f("fk_capital_line_verifications_movement_id_capital_movements"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_capital_line_verifications_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_capital_line_verifications")),
        sa.UniqueConstraint(
            "movement_id", "user_id", name=op.f("uq_capital_line_verifications_movement_id")
        ),
        schema="jini",
    )
    # Écrits en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.reports FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.report_changes FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.report_messages FROM jini_app")
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.capital_line_verifications FROM jini_app"
    )


def downgrade() -> None:
    op.drop_table("capital_line_verifications", schema="jini")
    op.drop_index(
        op.f("ix_jini_report_messages_report_id"), table_name="report_messages", schema="jini"
    )
    op.drop_table("report_messages", schema="jini")
    op.drop_index(
        op.f("ix_jini_report_changes_report_id"), table_name="report_changes", schema="jini"
    )
    op.drop_table("report_changes", schema="jini")
    op.drop_index(op.f("ix_jini_reports_object_id"), table_name="reports", schema="jini")
    op.drop_index(op.f("ix_jini_reports_handler_id"), table_name="reports", schema="jini")
    op.drop_table("reports", schema="jini")
