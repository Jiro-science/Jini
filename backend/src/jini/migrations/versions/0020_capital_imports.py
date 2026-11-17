"""Import du classeur réel : paramètres choisis et sort de chaque ligne (porteur, 17/11/2026).

Révision : 0020
Précédente : 0019

Nouvelles tables seulement (compatible avec le code précédent), en ajout seul.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "capital_imports",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("share_value", sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column("phase_prices", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("charges_nature", sa.String(length=32), nullable=True),
        sa.Column("charges_rationale", sa.Text(), nullable=True),
        sa.Column("occurred_on", sa.Date(), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_capital_imports_rationale_required")
        ),
        sa.CheckConstraint(
            "share_value IS NULL OR share_value > 0",
            name=op.f("ck_capital_imports_share_value_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_capital_imports_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_capital_imports_file_id_files")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_capital_imports")),
        sa.UniqueConstraint("content_sha256", name=op.f("uq_capital_imports_content_sha256")),
        schema="jini",
    )
    op.create_table(
        "capital_import_lines",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("import_id", sa.Uuid(), nullable=False),
        sa.Column("sheet", sa.String(length=80), nullable=False),
        sa.Column("row", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("shareholder_id", sa.Uuid(), nullable=True),
        sa.Column("label", sa.String(length=200), nullable=True),
        sa.Column("amount", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column("excess", sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column("choice", sa.String(length=32), nullable=True),
        sa.Column("choice_rationale", sa.Text(), nullable=True),
        sa.Column("promised", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("movement_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.CheckConstraint(
            "kind IN ('capital_contributions', 'fixed_charges', 'investment_promises', "
            "'company_loans')",
            name=op.f("ck_capital_import_lines_kind_known"),
        ),
        sa.CheckConstraint(
            "(shareholder_id IS NULL) <> (label IS NULL)",
            name=op.f("ck_capital_import_lines_who_once"),
        ),
        sa.ForeignKeyConstraint(
            ["import_id"],
            ["jini.capital_imports.id"],
            name=op.f("fk_capital_import_lines_import_id_capital_imports"),
        ),
        sa.ForeignKeyConstraint(
            ["shareholder_id"],
            ["jini.shareholders.id"],
            name=op.f("fk_capital_import_lines_shareholder_id_shareholders"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_capital_import_lines")),
        sa.UniqueConstraint(
            "import_id", "sheet", "row", name=op.f("uq_capital_import_lines_import_id")
        ),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_capital_import_lines_import_id"),
        "capital_import_lines",
        ["import_id"],
        unique=False,
        schema="jini",
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.capital_imports FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.capital_import_lines FROM jini_app")


def downgrade() -> None:
    op.drop_index(
        op.f("ix_jini_capital_import_lines_import_id"),
        table_name="capital_import_lines",
        schema="jini",
    )
    op.drop_table("capital_import_lines", schema="jini")
    op.drop_table("capital_imports", schema="jini")
