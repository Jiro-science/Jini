"""Recettes mensuelles (SPEC §6.C, lot 3).

Révision : 0016
Précédente : 0015

Nouvelle table seulement (compatible avec le code précédent), en ajout seul : une erreur se
corrige par une écriture liée (`corrects_id`), jamais par une modification.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "revenues",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("period", sa.Date(), nullable=False),
        sa.Column("category", sa.String(length=16), nullable=False),
        sa.Column("amount_original", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("amount_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=True),
        sa.Column("corrects_id", sa.Uuid(), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "category IN ('sales', 'funding_round', 'other')",
            name=op.f("ck_revenues_category_known"),
        ),
        sa.CheckConstraint("currency IN ('XAF', 'EUR')", name=op.f("ck_revenues_currency_known")),
        sa.CheckConstraint(
            "amount_original <> 0 AND amount_xaf <> 0", name=op.f("ck_revenues_amount_not_zero")
        ),
        sa.CheckConstraint(
            "char_length(description) BETWEEN 3 AND 500",
            name=op.f("ck_revenues_description_length"),
        ),
        sa.CheckConstraint(
            "corrects_id IS NOT NULL OR (amount_original > 0 AND amount_xaf > 0)",
            name=op.f("ck_revenues_positive_unless_correction"),
        ),
        sa.CheckConstraint(
            "extract(day from period) = 1", name=op.f("ck_revenues_period_is_month")
        ),
        sa.ForeignKeyConstraint(
            ["corrects_id"], ["jini.revenues.id"], name=op.f("fk_revenues_corrects_id_revenues")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_revenues_file_id_files")
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"], ["jini.users.id"], name=op.f("fk_revenues_recorded_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_revenues")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_revenues_period"), "revenues", ["period"], unique=False, schema="jini"
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.revenues FROM jini_app")


def downgrade() -> None:
    op.drop_index(op.f("ix_jini_revenues_period"), table_name="revenues", schema="jini")
    op.drop_table("revenues", schema="jini")
