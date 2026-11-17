"""Budgets mensuels par pôle (SPEC §6.C).

Révision : 0023
Précédente : 0022

Nouvelles tables seulement (compatible avec le code précédent), en ajout seul.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "budget_alerts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "level IN ('warning', 'over')", name=op.f("ck_budget_alerts_level_known")
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["jini.departments.id"],
            name=op.f("fk_budget_alerts_department_id_departments"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_budget_alerts")),
        sa.UniqueConstraint(
            "department_id", "month", "level", name=op.f("uq_budget_alerts_department_id")
        ),
        schema="jini",
    )
    op.create_table(
        "department_budgets",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("amount_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.UniqueConstraint("seq", name=op.f("uq_department_budgets_seq")),
        sa.CheckConstraint(
            "amount_xaf >= 0", name=op.f("ck_department_budgets_amount_not_negative")
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_department_budgets_rationale_required")
        ),
        sa.CheckConstraint(
            "extract(day from month) = 1", name=op.f("ck_department_budgets_month_first_day")
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["jini.departments.id"],
            name=op.f("fk_department_budgets_department_id_departments"),
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"], ["jini.users.id"], name=op.f("fk_department_budgets_recorded_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_department_budgets")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_department_budgets_department_id"),
        "department_budgets",
        ["department_id"],
        unique=False,
        schema="jini",
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.department_budgets FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.budget_alerts FROM jini_app")


def downgrade() -> None:
    op.drop_table("department_budgets", schema="jini")
    op.drop_table("budget_alerts", schema="jini")
