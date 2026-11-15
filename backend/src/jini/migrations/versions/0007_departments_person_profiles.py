"""Pôles et fiches des personnes (ticket #20, SPEC §3.1, §8.2, §8.3).

Révision : 0007
Précédente : 0006

- `departments` : pôles configurables ; jamais supprimés, désactivés (DELETE refusé au rôle
  applicatif par les privilèges par défaut).
- `person_profiles` : prénom, nom et adresse mail d'une personne, hors de la chaîne (D48).
- `function_assignments.department_id` devient une clé étrangère vers `departments`.
"""

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamps() -> list[sa.Column[datetime]]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "departments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.true(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_departments")),
        sa.UniqueConstraint("code", name=op.f("uq_departments_code")),
        schema="jini",
    )
    # Deux pôles actifs ne portent jamais le même nom (casse ignorée).
    op.create_index(
        "uq_departments_active_name",
        "departments",
        [sa.text("lower(name)")],
        unique=True,
        schema="jini",
        postgresql_where=sa.text("active"),
    )
    op.create_table(
        "person_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("given_name", sa.String(length=80), nullable=False),
        sa.Column("family_name", sa.String(length=80), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_person_profiles_user_id_users")
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_person_profiles")),
        schema="jini",
    )
    op.create_foreign_key(
        op.f("fk_function_assignments_department_id_departments"),
        "function_assignments",
        "departments",
        ["department_id"],
        ["id"],
        source_schema="jini",
        referent_schema="jini",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_function_assignments_department_id_departments"),
        "function_assignments",
        schema="jini",
        type_="foreignkey",
    )
    op.drop_table("person_profiles", schema="jini")
    op.drop_index("uq_departments_active_name", table_name="departments", schema="jini")
    op.drop_table("departments", schema="jini")
