"""Fonctions et qualités datées (ticket #15, SPEC §3.1).

Révision : 0005
Précédente : 0004

Tables classiques : le rôle applicatif lit, insère et met à jour (fin d'une fonction), sans DELETE
(privilèges par défaut). Liens vers la décision (#17) et le pôle (#20) sans clé étrangère tant que
ces tables n'existent pas.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTIONS = (
    "'president', 'general_manager', 'finance', 'department_head', 'employee', 'tech_admin', 'hr'"
)
CAPACITIES = "'founder', 'external_shareholder'"


def upgrade() -> None:
    op.create_table(
        "function_assignments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("function", sa.String(length=32), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("decision_id", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"function IN ({FUNCTIONS})", name=op.f("ck_function_assignments_function_known")
        ),
        sa.CheckConstraint(
            "ended_at IS NULL OR ended_at > started_at",
            name=op.f("ck_function_assignments_dates_ordered"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_function_assignments_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_function_assignments")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_function_assignments_user_id"),
        "function_assignments",
        ["user_id"],
        schema="jini",
    )
    op.create_table(
        "capacity_assignments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("capacity", sa.String(length=32), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"capacity IN ({CAPACITIES})", name=op.f("ck_capacity_assignments_capacity_known")
        ),
        sa.CheckConstraint(
            "ended_at IS NULL OR ended_at > started_at",
            name=op.f("ck_capacity_assignments_dates_ordered"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_capacity_assignments_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_capacity_assignments")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_capacity_assignments_user_id"),
        "capacity_assignments",
        ["user_id"],
        schema="jini",
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_jini_capacity_assignments_user_id"),
        table_name="capacity_assignments",
        schema="jini",
    )
    op.drop_table("capacity_assignments", schema="jini")
    op.drop_index(
        op.f("ix_jini_function_assignments_user_id"),
        table_name="function_assignments",
        schema="jini",
    )
    op.drop_table("function_assignments", schema="jini")
