"""Clôture et rapport mensuel, effets des décisions (pouvoirs, levées), cessions.

Révision : 0028
Précédente : 0027

Nouvelles tables seulement (compatible avec le code précédent), toutes en ajout seul
(SPEC §4.5, §5.4, §6.B, ADR-0039).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "monthly_report_notices",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_monthly_report_notices")),
        sa.UniqueConstraint("month", name=op.f("uq_monthly_report_notices_month")),
        schema="jini",
    )
    op.create_table(
        "decision_appointments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column("function", sa.String(length=32), nullable=True),
        sa.Column("capacity", sa.String(length=32), nullable=True),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "(kind = 'grant_capacity') = (capacity IS NOT NULL) "
            "AND (kind = 'grant_capacity') = (function IS NULL)",
            name=op.f("ck_decision_appointments_target_once"),
        ),
        sa.CheckConstraint(
            "kind IN ('appoint', 'end_function', 'grant_capacity')",
            name=op.f("ck_decision_appointments_kind_known"),
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_decision_appointments_decision_id_decisions"),
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["jini.departments.id"],
            name=op.f("fk_decision_appointments_department_id_departments"),
        ),
        sa.ForeignKeyConstraint(
            ["person_id"], ["jini.users.id"], name=op.f("fk_decision_appointments_person_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decision_appointments")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_decision_appointments_decision_id"),
        "decision_appointments",
        ["decision_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_decision_appointments_person_id"),
        "decision_appointments",
        ["person_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "decision_effects",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.String(length=8), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('lift', 'cancel')", name=op.f("ck_decision_effects_outcome_known")
        ),
        sa.CheckConstraint(
            "target_type IN ('statutory_change', 'dividend_distribution')",
            name=op.f("ck_decision_effects_target_type_known"),
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_decision_effects_decision_id_decisions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decision_effects")),
        sa.UniqueConstraint("decision_id", name=op.f("uq_decision_effects_decision_id")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_decision_effects_target_id"),
        "decision_effects",
        ["target_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "transfer_approvals",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("movement_id", sa.Uuid(), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_transfer_approvals_decision_id_decisions"),
        ),
        sa.ForeignKeyConstraint(
            ["movement_id"],
            ["jini.capital_movements.id"],
            name=op.f("fk_transfer_approvals_movement_id_capital_movements"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transfer_approvals")),
        sa.UniqueConstraint("movement_id", name=op.f("uq_transfer_approvals_movement_id")),
        schema="jini",
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.monthly_report_notices FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.decision_appointments FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.decision_effects FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.transfer_approvals FROM jini_app")


def downgrade() -> None:
    op.drop_table("transfer_approvals", schema="jini")
    op.drop_table("decision_effects", schema="jini")
    op.drop_table("decision_appointments", schema="jini")
    op.drop_table("monthly_report_notices", schema="jini")
