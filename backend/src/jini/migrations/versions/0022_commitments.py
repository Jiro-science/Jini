"""Engagements récurrents (SPEC §6.D).

Révision : 0022
Précédente : 0021

Nouvelles tables seulement (compatible avec le code précédent), en ajout seul.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "commitment_reminders",
    "commitment_occurrences",
    "commitment_events",
    "commitment_amounts",
    "commitments",
)


def upgrade() -> None:
    op.create_table(
        "commitments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("referent_id", sa.Uuid(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("periodicity", sa.String(length=16), nullable=False),
        sa.Column("first_due_on", sa.Date(), nullable=False),
        sa.Column("auto_renew", sa.Boolean(), nullable=False),
        sa.Column("termination_deadline", sa.Date(), nullable=True),
        sa.Column("reminder_days", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('rent', 'insurance', 'telecom', 'software', 'hosting', 'domain', "
            "'service_contract', 'equipment_rental', 'membership', 'other')",
            name=op.f("ck_commitments_kind_known"),
        ),
        sa.CheckConstraint(
            "periodicity IN ('monthly', 'quarterly', 'yearly')",
            name=op.f("ck_commitments_periodicity_known"),
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 3 AND 120", name=op.f("ck_commitments_name_length")
        ),
        sa.CheckConstraint(
            "char_length(rationale) BETWEEN 3 AND 500", name=op.f("ck_commitments_rationale_length")
        ),
        sa.CheckConstraint(
            "reminder_days BETWEEN 1 AND 365", name=op.f("ck_commitments_reminder_days_range")
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["jini.expense_categories.id"],
            name=op.f("fk_commitments_category_id_expense_categories"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_commitments_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["jini.departments.id"],
            name=op.f("fk_commitments_department_id_departments"),
        ),
        sa.ForeignKeyConstraint(
            ["referent_id"], ["jini.users.id"], name=op.f("fk_commitments_referent_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_commitments")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_commitments_referent_id"),
        "commitments",
        ["referent_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "commitment_amounts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("commitment_id", sa.Uuid(), nullable=False),
        sa.Column("amount_original", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("amount_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "currency IN ('XAF', 'EUR')", name=op.f("ck_commitment_amounts_currency_known")
        ),
        sa.CheckConstraint(
            "amount_original > 0 AND amount_xaf > 0",
            name=op.f("ck_commitment_amounts_amounts_positive"),
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_commitment_amounts_rationale_required")
        ),
        sa.ForeignKeyConstraint(
            ["commitment_id"],
            ["jini.commitments.id"],
            name=op.f("fk_commitment_amounts_commitment_id_commitments"),
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"], ["jini.users.id"], name=op.f("fk_commitment_amounts_recorded_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_commitment_amounts")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_commitment_amounts_commitment_id"),
        "commitment_amounts",
        ["commitment_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "commitment_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("commitment_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("deadline", sa.Date(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(kind IN ('renewal_yes', 'renewal_no')) = (deadline IS NOT NULL)",
            name=op.f("ck_commitment_events_deadline_for_renewal"),
        ),
        sa.CheckConstraint(
            "kind = 'renewal_yes' OR char_length(reason) >= 3",
            name=op.f("ck_commitment_events_reason_required"),
        ),
        sa.CheckConstraint(
            "kind IN ('suspended', 'resumed', 'stopped', 'renewal_yes', 'renewal_no')",
            name=op.f("ck_commitment_events_kind_known"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_commitment_events_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["commitment_id"],
            ["jini.commitments.id"],
            name=op.f("fk_commitment_events_commitment_id_commitments"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_commitment_events")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_commitment_events_commitment_id"),
        "commitment_events",
        ["commitment_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "commitment_occurrences",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("commitment_id", sa.Uuid(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("expense_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["commitment_id"],
            ["jini.commitments.id"],
            name=op.f("fk_commitment_occurrences_commitment_id_commitments"),
        ),
        sa.ForeignKeyConstraint(
            ["expense_id"],
            ["jini.expenses.id"],
            name=op.f("fk_commitment_occurrences_expense_id_expenses"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_commitment_occurrences")),
        sa.UniqueConstraint(
            "commitment_id", "due_on", name=op.f("uq_commitment_occurrences_commitment_id")
        ),
        sa.UniqueConstraint("expense_id", name=op.f("uq_commitment_occurrences_expense_id")),
        schema="jini",
    )
    op.create_table(
        "commitment_reminders",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("commitment_id", sa.Uuid(), nullable=False),
        sa.Column("deadline", sa.Date(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["commitment_id"],
            ["jini.commitments.id"],
            name=op.f("fk_commitment_reminders_commitment_id_commitments"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_commitment_reminders")),
        sa.UniqueConstraint(
            "commitment_id", "deadline", name=op.f("uq_commitment_reminders_commitment_id")
        ),
        schema="jini",
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.commitments FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.commitment_amounts FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.commitment_events FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.commitment_occurrences FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.commitment_reminders FROM jini_app")


def downgrade() -> None:
    for table in TABLES:
        op.drop_table(table, schema="jini")
