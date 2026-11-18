"""Paramètres statutaires et dividendes (SPEC §7.1, §5.5, §6.B, RG-09).

Révision : 0026
Précédente : 0025

Nouvelles tables seulement (compatible avec le code précédent), toutes en ajout seul.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:

    op.create_table(
        "dividend_distributions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("fiscal_year", sa.Integer(), nullable=False),
        sa.Column("profit_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("retained_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("share_capital_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("reserve_before_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("reserve_allocation_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("amount_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("reserve_rate", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("reserve_cap", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("rule", sa.String(length=32), nullable=False),
        sa.Column("proposed_by", sa.Uuid(), nullable=False),
        sa.Column("proposed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "rule IN ('pro_rata_shares', 'pro_rata_paid_capital')",
            name=op.f("ck_dividend_distributions_rule_known"),
        ),
        sa.CheckConstraint(
            "amount_xaf > 0 AND reserve_allocation_xaf >= 0 AND retained_xaf >= 0 "
            "AND share_capital_xaf > 0 AND reserve_before_xaf >= 0",
            name=op.f("ck_dividend_distributions_amounts_valid"),
        ),
        sa.CheckConstraint(
            "fiscal_year BETWEEN 2000 AND 2200",
            name=op.f("ck_dividend_distributions_fiscal_year_range"),
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_dividend_distributions_decision_id_decisions"),
        ),
        sa.ForeignKeyConstraint(
            ["proposed_by"],
            ["jini.users.id"],
            name=op.f("fk_dividend_distributions_proposed_by_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dividend_distributions")),
        schema="jini",
    )
    op.create_table(
        "statutory_changes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("proposed_by", sa.Uuid(), nullable=False),
        sa.Column("proposed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_statutory_changes_rationale_required")
        ),
        sa.CheckConstraint(
            "char_length(value) BETWEEN 1 AND 500", name=op.f("ck_statutory_changes_value_length")
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_statutory_changes_decision_id_decisions"),
        ),
        sa.ForeignKeyConstraint(
            ["proposed_by"], ["jini.users.id"], name=op.f("fk_statutory_changes_proposed_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_statutory_changes")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_statutory_changes_key"),
        "statutory_changes",
        ["key"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "dividend_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("distribution_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('validated', 'rejected', 'opposed', 'lifted', 'cancelled', 'effective')",
            name=op.f("ck_dividend_events_kind_known"),
        ),
        sa.CheckConstraint(
            "kind NOT IN ('rejected', 'opposed') OR char_length(reason) >= 3",
            name=op.f("ck_dividend_events_reason_required"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_dividend_events_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["distribution_id"],
            ["jini.dividend_distributions.id"],
            name=op.f("fk_dividend_events_distribution_id_dividend_distributions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dividend_events")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_dividend_events_distribution_id"),
        "dividend_events",
        ["distribution_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "dividend_lines",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("distribution_id", sa.Uuid(), nullable=False),
        sa.Column("shareholder_id", sa.Uuid(), nullable=False),
        sa.Column("weight", sa.BigInteger(), nullable=False),
        sa.Column("amount_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.CheckConstraint(
            "weight > 0 AND amount_xaf > 0", name=op.f("ck_dividend_lines_line_positive")
        ),
        sa.ForeignKeyConstraint(
            ["distribution_id"],
            ["jini.dividend_distributions.id"],
            name=op.f("fk_dividend_lines_distribution_id_dividend_distributions"),
        ),
        sa.ForeignKeyConstraint(
            ["shareholder_id"],
            ["jini.shareholders.id"],
            name=op.f("fk_dividend_lines_shareholder_id_shareholders"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dividend_lines")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_dividend_lines_distribution_id"),
        "dividend_lines",
        ["distribution_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_dividend_lines_shareholder_id"),
        "dividend_lines",
        ["shareholder_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "statutory_change_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("change_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('validated', 'rejected', 'opposed', 'lifted', 'cancelled', 'effective')",
            name=op.f("ck_statutory_change_events_kind_known"),
        ),
        sa.CheckConstraint(
            "kind NOT IN ('rejected', 'opposed') OR char_length(reason) >= 3",
            name=op.f("ck_statutory_change_events_reason_required"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_statutory_change_events_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["change_id"],
            ["jini.statutory_changes.id"],
            name=op.f("fk_statutory_change_events_change_id_statutory_changes"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_statutory_change_events")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_statutory_change_events_change_id"),
        "statutory_change_events",
        ["change_id"],
        unique=False,
        schema="jini",
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.statutory_changes FROM jini_app")
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.statutory_change_events FROM jini_app"
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.dividend_distributions FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.dividend_lines FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.dividend_events FROM jini_app")


def downgrade() -> None:
    op.drop_table("statutory_change_events", schema="jini")
    op.drop_table("dividend_lines", schema="jini")
    op.drop_table("dividend_events", schema="jini")
    op.drop_table("statutory_changes", schema="jini")
    op.drop_table("dividend_distributions", schema="jini")
