"""Prêts à l'entreprise : associés et tiers (SPEC §6.B, porteur 17/11/2026).

Révision : 0024
Précédente : 0023

Nouvelles tables seulement (compatible avec le code précédent), en ajout seul.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company_loans",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("lender_kind", sa.String(length=16), nullable=False),
        sa.Column("shareholder_id", sa.Uuid(), nullable=True),
        sa.Column("lender_name", sa.String(length=140), nullable=True),
        sa.Column("amount_original", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("amount_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("granted_on", sa.Date(), nullable=False),
        sa.Column("maturity_on", sa.Date(), nullable=True),
        sa.Column("monthly_interest_rate", sa.Numeric(precision=7, scale=4), nullable=True),
        sa.Column("conditions", sa.Text(), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(lender_kind = 'shareholder') = (shareholder_id IS NOT NULL) "
            "AND (lender_kind = 'third_party') = (lender_name IS NOT NULL)",
            name=op.f("ck_company_loans_lender_once"),
        ),
        sa.CheckConstraint(
            "currency IN ('XAF', 'EUR')", name=op.f("ck_company_loans_currency_known")
        ),
        sa.CheckConstraint(
            "lender_kind IN ('shareholder', 'third_party')",
            name=op.f("ck_company_loans_lender_kind_known"),
        ),
        sa.CheckConstraint(
            "amount_original > 0 AND amount_xaf > 0", name=op.f("ck_company_loans_amounts_positive")
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_company_loans_rationale_required")
        ),
        sa.CheckConstraint(
            "maturity_on IS NULL OR maturity_on >= granted_on",
            name=op.f("ck_company_loans_dates_ordered"),
        ),
        sa.CheckConstraint(
            "monthly_interest_rate IS NULL OR monthly_interest_rate BETWEEN 0 AND 100",
            name=op.f("ck_company_loans_rate_range"),
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"], ["jini.users.id"], name=op.f("fk_company_loans_recorded_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["shareholder_id"],
            ["jini.shareholders.id"],
            name=op.f("fk_company_loans_shareholder_id_shareholders"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_loans")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_company_loans_shareholder_id"),
        "company_loans",
        ["shareholder_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "loan_repayments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("loan_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("amount_original", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("amount_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "currency IN ('XAF', 'EUR')", name=op.f("ck_loan_repayments_currency_known")
        ),
        sa.CheckConstraint(
            "kind IN ('principal', 'interest')", name=op.f("ck_loan_repayments_kind_known")
        ),
        sa.CheckConstraint(
            "amount_original > 0 AND amount_xaf > 0",
            name=op.f("ck_loan_repayments_amounts_positive"),
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_loan_repayments_rationale_required")
        ),
        sa.ForeignKeyConstraint(
            ["loan_id"],
            ["jini.company_loans.id"],
            name=op.f("fk_loan_repayments_loan_id_company_loans"),
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"], ["jini.users.id"], name=op.f("fk_loan_repayments_recorded_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_loan_repayments")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_loan_repayments_loan_id"),
        "loan_repayments",
        ["loan_id"],
        unique=False,
        schema="jini",
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.company_loans FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.loan_repayments FROM jini_app")


def downgrade() -> None:
    op.drop_table("loan_repayments", schema="jini")
    op.drop_table("company_loans", schema="jini")
