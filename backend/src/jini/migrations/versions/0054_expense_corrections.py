"""Correction d'une dépense payée (ADR-0055) : la différence proposée, puis la décision.

Deux tables en ajout seul ; rien d'existant ne change, la version précédente du code les ignore.

Revision ID: 0054
Revises: 0053
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0054"
down_revision: str | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "expense_corrections",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("expense_id", sa.Uuid(), nullable=False),
        sa.Column("difference_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("proposed_by", sa.Uuid(), nullable=False),
        sa.Column("proposed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "difference_xaf <> 0", name=op.f("ck_expense_corrections_difference_not_zero")
        ),
        sa.CheckConstraint(
            "char_length(rationale) BETWEEN 3 AND 500",
            name=op.f("ck_expense_corrections_rationale_length"),
        ),
        sa.ForeignKeyConstraint(
            ["expense_id"],
            ["jini.expenses.id"],
            name=op.f("fk_expense_corrections_expense_id_expenses"),
        ),
        sa.ForeignKeyConstraint(
            ["proposed_by"],
            ["jini.users.id"],
            name=op.f("fk_expense_corrections_proposed_by_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_corrections")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_expense_corrections_expense_id"),
        "expense_corrections",
        ["expense_id"],
        schema="jini",
    )
    op.create_table(
        "expense_correction_decisions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("correction_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('approved', 'rejected')",
            name=op.f("ck_expense_correction_decisions_kind_known"),
        ),
        sa.CheckConstraint(
            "kind = 'approved' OR char_length(reason) >= 3",
            name=op.f("ck_expense_correction_decisions_reason_required"),
        ),
        sa.ForeignKeyConstraint(
            ["correction_id"],
            ["jini.expense_corrections.id"],
            name=op.f("fk_expense_correction_decisions_correction"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["jini.users.id"],
            name=op.f("fk_expense_correction_decisions_actor_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_correction_decisions")),
        sa.UniqueConstraint(
            "correction_id", name=op.f("uq_expense_correction_decisions_correction_id")
        ),
        schema="jini",
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.expense_corrections FROM jini_app")
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.expense_correction_decisions FROM jini_app"
    )


def downgrade() -> None:
    op.drop_table("expense_correction_decisions", schema="jini")
    op.drop_table("expense_corrections", schema="jini")
