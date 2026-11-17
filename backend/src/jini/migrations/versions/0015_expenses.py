"""Dépenses : catégories, dépenses, justificatifs, validations (SPEC §6.C, §5.3, lot 3).

Révision : 0015
Précédente : 0014

Nouvelles tables seulement (compatible avec le code précédent). `expenses`, `expense_files` et
`expense_events` sont en ajout seul (« rien ne s'efface ») : UPDATE retiré au rôle applicatif.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "expense_categories",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 2 AND 80", name=op.f("ck_expense_categories_name_length")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_expense_categories_created_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_categories")),
        sa.UniqueConstraint("name", name=op.f("uq_expense_categories_name")),
        schema="jini",
    )
    op.create_table(
        "expenses",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("amount_original", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("amount_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("spent_on", sa.Date(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("paid_by", sa.String(length=16), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("currency IN ('XAF', 'EUR')", name=op.f("ck_expenses_currency_known")),
        sa.CheckConstraint(
            "paid_by IN ('company', 'employee')", name=op.f("ck_expenses_paid_by_known")
        ),
        sa.CheckConstraint(
            "amount_original > 0 AND amount_xaf > 0", name=op.f("ck_expenses_amounts_positive")
        ),
        sa.CheckConstraint(
            "char_length(description) BETWEEN 3 AND 500",
            name=op.f("ck_expenses_description_length"),
        ),
        sa.CheckConstraint(
            "char_length(rationale) BETWEEN 3 AND 500", name=op.f("ck_expenses_rationale_length")
        ),
        sa.ForeignKeyConstraint(
            ["author_id"], ["jini.users.id"], name=op.f("fk_expenses_author_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["jini.expense_categories.id"],
            name=op.f("fk_expenses_category_id_expense_categories"),
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["jini.departments.id"],
            name=op.f("fk_expenses_department_id_departments"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expenses")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_expenses_author_id"), "expenses", ["author_id"], unique=False, schema="jini"
    )
    op.create_index(
        op.f("ix_jini_expenses_department_id"),
        "expenses",
        ["department_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "expense_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("expense_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind = 'approved' OR char_length(reason) >= 3",
            name=op.f("ck_expense_events_reason_required"),
        ),
        sa.CheckConstraint(
            "kind IN ('approved', 'rejected')", name=op.f("ck_expense_events_kind_known")
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_expense_events_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["expense_id"], ["jini.expenses.id"], name=op.f("fk_expense_events_expense_id_expenses")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_events")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_expense_events_expense_id"),
        "expense_events",
        ["expense_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "expense_files",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("expense_id", sa.Uuid(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["expense_id"], ["jini.expenses.id"], name=op.f("fk_expense_files_expense_id_expenses")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_expense_files_file_id_files")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_files")),
        sa.UniqueConstraint("expense_id", "file_id", name=op.f("uq_expense_files_expense_id")),
        schema="jini",
    )
    op.create_table(
        "expense_reminders",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("expense_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "stage IN ('author', 'validator')", name=op.f("ck_expense_reminders_stage_known")
        ),
        sa.ForeignKeyConstraint(
            ["expense_id"],
            ["jini.expenses.id"],
            name=op.f("fk_expense_reminders_expense_id_expenses"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_reminders")),
        sa.UniqueConstraint("expense_id", "stage", name=op.f("uq_expense_reminders_expense_id")),
        schema="jini",
    )
    # Écrits en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.expenses FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.expense_files FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.expense_events FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.expense_reminders FROM jini_app")


def downgrade() -> None:
    op.drop_table("expense_reminders", schema="jini")
    op.drop_table("expense_files", schema="jini")
    op.drop_index(
        op.f("ix_jini_expense_events_expense_id"), table_name="expense_events", schema="jini"
    )
    op.drop_table("expense_events", schema="jini")
    op.drop_index(op.f("ix_jini_expenses_department_id"), table_name="expenses", schema="jini")
    op.drop_index(op.f("ix_jini_expenses_author_id"), table_name="expenses", schema="jini")
    op.drop_table("expenses", schema="jini")
    op.drop_table("expense_categories", schema="jini")
