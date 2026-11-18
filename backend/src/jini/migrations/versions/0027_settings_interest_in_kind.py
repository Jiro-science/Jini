"""Réglages courants en données, intérêts des prêts et valorisation des apports en nature.

Révision : 0027
Précédente : 0026

Nouvelles tables seulement (compatible avec le code précédent), toutes en ajout seul
(SPEC §7.2, §6.B, ADR-0038).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "setting_changes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", sa.String(length=32), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_setting_changes_rationale_required")
        ),
        sa.CheckConstraint(
            "char_length(value) BETWEEN 1 AND 32", name=op.f("ck_setting_changes_value_length")
        ),
        sa.ForeignKeyConstraint(
            ["changed_by"], ["jini.users.id"], name=op.f("fk_setting_changes_changed_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_setting_changes")),
        sa.UniqueConstraint("seq", name=op.f("uq_setting_changes_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_setting_changes_key"), "setting_changes", ["key"], unique=False, schema="jini"
    )
    op.create_table(
        "loan_interest_terms",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("loan_id", sa.Uuid(), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("day_count", sa.String(length=16), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("needs_approval", sa.Boolean(), nullable=False),
        sa.Column("proposed_by", sa.Uuid(), nullable=False),
        sa.Column("proposed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "day_count IN ('30_360', 'actual_365')",
            name=op.f("ck_loan_interest_terms_day_count_known"),
        ),
        sa.CheckConstraint(
            "method IN ('none', 'simple', 'compound')",
            name=op.f("ck_loan_interest_terms_method_known"),
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_loan_interest_terms_rationale_required")
        ),
        sa.ForeignKeyConstraint(
            ["loan_id"],
            ["jini.company_loans.id"],
            name=op.f("fk_loan_interest_terms_loan_id_company_loans"),
        ),
        sa.ForeignKeyConstraint(
            ["proposed_by"],
            ["jini.users.id"],
            name=op.f("fk_loan_interest_terms_proposed_by_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_loan_interest_terms")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_loan_interest_terms_loan_id"),
        "loan_interest_terms",
        ["loan_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "in_kind_valuations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("movement_id", sa.Uuid(), nullable=False),
        sa.Column("method", sa.String(length=32), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "method <> 'unanimous_agreement' OR decision_id IS NOT NULL",
            name=op.f("ck_in_kind_valuations_agreement_linked"),
        ),
        sa.CheckConstraint(
            "method IN ('unanimous_agreement', 'contribution_auditor', 'independent_expert', "
            "'invoice_or_quote')",
            name=op.f("ck_in_kind_valuations_method_known"),
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_in_kind_valuations_decision_id_decisions"),
        ),
        sa.ForeignKeyConstraint(
            ["movement_id"],
            ["jini.capital_movements.id"],
            name=op.f("fk_in_kind_valuations_movement_id_capital_movements"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_in_kind_valuations")),
        sa.UniqueConstraint("movement_id", name=op.f("uq_in_kind_valuations_movement_id")),
        schema="jini",
    )
    op.create_table(
        "loan_interest_reviews",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("terms_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.Uuid(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "outcome = 'approved' OR char_length(reason) >= 3",
            name=op.f("ck_loan_interest_reviews_reason_required"),
        ),
        sa.CheckConstraint(
            "outcome IN ('approved', 'rejected')",
            name=op.f("ck_loan_interest_reviews_outcome_known"),
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["jini.users.id"],
            name=op.f("fk_loan_interest_reviews_reviewed_by_users"),
        ),
        sa.ForeignKeyConstraint(
            ["terms_id"],
            ["jini.loan_interest_terms.id"],
            name=op.f("fk_loan_interest_reviews_terms_id_loan_interest_terms"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_loan_interest_reviews")),
        sa.UniqueConstraint("terms_id", name=op.f("uq_loan_interest_reviews_terms_id")),
        schema="jini",
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.setting_changes FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.loan_interest_terms FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.loan_interest_reviews FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.in_kind_valuations FROM jini_app")


def downgrade() -> None:
    op.drop_table("in_kind_valuations", schema="jini")
    op.drop_table("loan_interest_reviews", schema="jini")
    op.drop_table("loan_interest_terms", schema="jini")
    op.drop_table("setting_changes", schema="jini")
