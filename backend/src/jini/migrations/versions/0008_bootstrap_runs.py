"""Initialisation : exécutions, réponses, lien des fonctions et qualités (ticket #16, ADR-0022).

Révision : 0008
Précédente : 0007

- `bootstrap_runs` et `bootstrap_reviews` : en ajout seul, le rôle applicatif perd UPDATE (il
  n'a déjà pas DELETE par les privilèges par défaut).
- `function_assignments.bootstrap_run_id` et `capacity_assignments.bootstrap_run_id` : colonnes
  ajoutées, vides pour les lignes existantes. Compatible avec le code précédent, qui les ignore.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ASSIGNMENT_TABLES = ("function_assignments", "capacity_assignments")


def upgrade() -> None:
    op.create_table(
        "bootstrap_runs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("file_sha256", sa.LargeBinary(length=32), nullable=False),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bootstrap_runs")),
        schema="jini",
    )
    op.create_table(
        "bootstrap_reviews",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('confirmed', 'contested')",
            name=op.f("ck_bootstrap_reviews_outcome_known"),
        ),
        sa.CheckConstraint(
            "(outcome = 'contested') = (reason IS NOT NULL)",
            name=op.f("ck_bootstrap_reviews_reason_when_contested"),
        ),
        sa.CheckConstraint(
            "char_length(reason) <= 500", name=op.f("ck_bootstrap_reviews_reason_length")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["jini.bootstrap_runs.id"],
            name=op.f("fk_bootstrap_reviews_run_id_bootstrap_runs"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_bootstrap_reviews_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bootstrap_reviews")),
        sa.UniqueConstraint("run_id", "user_id", name=op.f("uq_bootstrap_reviews_run_id")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_bootstrap_reviews_run_id"), "bootstrap_reviews", ["run_id"], schema="jini"
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.bootstrap_runs FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.bootstrap_reviews FROM jini_app")
    for table in ASSIGNMENT_TABLES:
        op.add_column(table, sa.Column("bootstrap_run_id", sa.Uuid(), nullable=True), schema="jini")
        op.create_foreign_key(
            op.f(f"fk_{table}_bootstrap_run_id_bootstrap_runs"),
            table,
            "bootstrap_runs",
            ["bootstrap_run_id"],
            ["id"],
            source_schema="jini",
            referent_schema="jini",
        )
        op.create_index(
            op.f(f"ix_jini_{table}_bootstrap_run_id"), table, ["bootstrap_run_id"], schema="jini"
        )


def downgrade() -> None:
    for table in ASSIGNMENT_TABLES:
        op.drop_index(op.f(f"ix_jini_{table}_bootstrap_run_id"), table_name=table, schema="jini")
        op.drop_constraint(
            op.f(f"fk_{table}_bootstrap_run_id_bootstrap_runs"),
            table,
            schema="jini",
            type_="foreignkey",
        )
        op.drop_column(table, "bootstrap_run_id", schema="jini")
    op.drop_index(
        op.f("ix_jini_bootstrap_reviews_run_id"), table_name="bootstrap_reviews", schema="jini"
    )
    op.drop_table("bootstrap_reviews", schema="jini")
    op.drop_table("bootstrap_runs", schema="jini")
