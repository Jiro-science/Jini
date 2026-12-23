"""Réinitialisation des facteurs d'une personne (ADR-0014, ADR-0052, #70).

Révision : 0043
Précédente : 0042

Trois nouvelles tables en ajout seul : demandes, confirmations d'identité et exécutions.
Compatible avec le code précédent (que des ajouts) ; le retour arrière supprime ces tables
seulement.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("factor_resets", "factor_reset_confirmations", "factor_reset_executions")


def upgrade() -> None:
    op.create_table(
        "factor_resets",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("person_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("opened_by", sa.Uuid(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(reason) BETWEEN 3 AND 500", name=op.f("ck_factor_resets_reason_length")
        ),
        sa.CheckConstraint("person_id <> opened_by", name=op.f("ck_factor_resets_not_for_oneself")),
        sa.ForeignKeyConstraint(
            ["opened_by"], ["jini.users.id"], name=op.f("fk_factor_resets_opened_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["person_id"], ["jini.users.id"], name=op.f("fk_factor_resets_person_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_factor_resets")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_factor_resets_person_id"),
        "factor_resets",
        ["person_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "factor_reset_confirmations",
        sa.Column("reset_id", sa.Uuid(), nullable=False),
        sa.Column("confirmed_by", sa.Uuid(), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "method IN ('in_person', 'video')",
            name=op.f("ck_factor_reset_confirmations_method_known"),
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by"],
            ["jini.users.id"],
            name=op.f("fk_factor_reset_confirmations_confirmed_by_users"),
        ),
        sa.ForeignKeyConstraint(
            ["reset_id"],
            ["jini.factor_resets.id"],
            name=op.f("fk_factor_reset_confirmations_reset_id_factor_resets"),
        ),
        sa.PrimaryKeyConstraint(
            "reset_id", "confirmed_by", name=op.f("pk_factor_reset_confirmations")
        ),
        schema="jini",
    )
    op.create_table(
        "factor_reset_executions",
        sa.Column("reset_id", sa.Uuid(), nullable=False),
        sa.Column("executed_by", sa.Uuid(), nullable=False),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sessions_ended", sa.Integer(), nullable=False),
        sa.Column("factors_removed", sa.Integer(), nullable=False),
        sa.Column("recovery_sent", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["executed_by"],
            ["jini.users.id"],
            name=op.f("fk_factor_reset_executions_executed_by_users"),
        ),
        sa.ForeignKeyConstraint(
            ["reset_id"],
            ["jini.factor_resets.id"],
            name=op.f("fk_factor_reset_executions_reset_id_factor_resets"),
        ),
        sa.PrimaryKeyConstraint("reset_id", name=op.f("pk_factor_reset_executions")),
        schema="jini",
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.factor_resets FROM jini_app")
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.factor_reset_confirmations FROM jini_app"
    )
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.factor_reset_executions FROM jini_app"
    )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table, schema="jini")
