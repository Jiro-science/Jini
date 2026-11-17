"""Programmes d'investissement, phases et levées ; levée d'une souscription (SPEC §6.B).

Révision : 0025
Précédente : 0024

Nouvelles tables (en ajout seul) et une colonne facultative sur `capital_movements` : compatible
avec le code précédent, qui l'ignore.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "investment_programs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 3 AND 120", name=op.f("ck_investment_programs_name_length")
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_investment_programs_rationale_required")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_investment_programs_created_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_investment_programs")),
        schema="jini",
    )
    op.create_table(
        "program_phases",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("program_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 2 AND 120", name=op.f("ck_program_phases_name_length")
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_program_phases_rationale_required")
        ),
        sa.CheckConstraint(
            "position BETWEEN 1 AND 50", name=op.f("ck_program_phases_position_range")
        ),
        sa.ForeignKeyConstraint(
            ["program_id"],
            ["jini.investment_programs.id"],
            name=op.f("fk_program_phases_program_id_investment_programs"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_program_phases")),
        sa.UniqueConstraint("program_id", "position", name=op.f("uq_program_phases_program_id")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_program_phases_program_id"),
        "program_phases",
        ["program_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "funding_rounds",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("program_id", sa.Uuid(), nullable=True),
        sa.Column("phase_id", sa.Uuid(), nullable=True),
        sa.Column("reference_price", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column("founder_price", sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column("valuation_xaf", sa.Numeric(precision=20, scale=0), nullable=True),
        sa.Column("opened_on", sa.Date(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 3 AND 120", name=op.f("ck_funding_rounds_name_length")
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_funding_rounds_rationale_required")
        ),
        sa.CheckConstraint(
            "founder_price IS NULL OR founder_price > 0",
            name=op.f("ck_funding_rounds_founder_price_positive"),
        ),
        sa.CheckConstraint(
            "phase_id IS NULL OR program_id IS NOT NULL",
            name=op.f("ck_funding_rounds_phase_needs_program"),
        ),
        sa.CheckConstraint(
            "reference_price > 0", name=op.f("ck_funding_rounds_reference_price_positive")
        ),
        sa.CheckConstraint(
            "valuation_xaf IS NULL OR valuation_xaf > 0",
            name=op.f("ck_funding_rounds_valuation_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_funding_rounds_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_funding_rounds_decision_id_decisions"),
        ),
        sa.ForeignKeyConstraint(
            ["phase_id"],
            ["jini.program_phases.id"],
            name=op.f("fk_funding_rounds_phase_id_program_phases"),
        ),
        sa.ForeignKeyConstraint(
            ["program_id"],
            ["jini.investment_programs.id"],
            name=op.f("fk_funding_rounds_program_id_investment_programs"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_funding_rounds")),
        schema="jini",
    )
    op.add_column(
        "capital_movements", sa.Column("funding_round_id", sa.Uuid(), nullable=True), schema="jini"
    )
    op.create_foreign_key(
        op.f("fk_capital_movements_funding_round_id_funding_rounds"),
        "capital_movements",
        "funding_rounds",
        ["funding_round_id"],
        ["id"],
        source_schema="jini",
        referent_schema="jini",
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.investment_programs FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.program_phases FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.funding_rounds FROM jini_app")


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_capital_movements_funding_round_id_funding_rounds"),
        "capital_movements",
        schema="jini",
        type_="foreignkey",
    )
    op.drop_column("capital_movements", "funding_round_id", schema="jini")
    op.drop_table("funding_rounds", schema="jini")
    op.drop_table("program_phases", schema="jini")
    op.drop_table("investment_programs", schema="jini")
