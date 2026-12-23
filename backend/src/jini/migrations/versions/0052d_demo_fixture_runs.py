"""Suivi versionné et relançable des imports de fixtures de démonstration.

Révision : 0052d (0041 puis 0053 autrefois, voir `jini.demo.renumber`) : un numéro à part, que
`main` n'utilisera jamais
Précédente : 0052

Les tables sont réservées au job d'import. L'API ne reçoit aucun droit sur elles.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0052d"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Base de démo d'avant le changement de numéro : les tables y sont déjà.
    if op.get_bind().scalar(sa.text("SELECT to_regclass('jini.demo_fixture_runs')")) is not None:
        return
    op.create_table(
        "demo_fixture_runs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("fixture_key", sa.String(length=80), nullable=False),
        sa.Column("fixture_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "fixture_version >= 1", name=op.f("ck_demo_fixture_runs_fixture_version_positive")
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name=op.f("ck_demo_fixture_runs_status_known"),
        ),
        sa.CheckConstraint(
            "(status = 'pending' AND started_at IS NULL "
            "AND finished_at IS NULL AND error_code IS NULL) OR "
            "(status = 'running' AND started_at IS NOT NULL "
            "AND finished_at IS NULL AND error_code IS NULL) OR "
            "(status = 'completed' AND started_at IS NOT NULL "
            "AND finished_at IS NOT NULL AND error_code IS NULL) OR "
            "(status = 'failed' AND started_at IS NOT NULL "
            "AND finished_at IS NOT NULL AND error_code IS NOT NULL)",
            name=op.f("ck_demo_fixture_runs_status_timestamps_consistent"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_demo_fixture_runs")),
        sa.UniqueConstraint(
            "fixture_key", "fixture_version", name=op.f("uq_demo_fixture_runs_fixture_key")
        ),
        schema="jini",
    )
    op.create_table(
        "demo_fixture_steps",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("step_key", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name=op.f("ck_demo_fixture_steps_status_known"),
        ),
        sa.CheckConstraint(
            "(status = 'pending' AND started_at IS NULL "
            "AND finished_at IS NULL AND error_code IS NULL) OR "
            "(status = 'running' AND started_at IS NOT NULL "
            "AND finished_at IS NULL AND error_code IS NULL) OR "
            "(status = 'completed' AND started_at IS NOT NULL "
            "AND finished_at IS NOT NULL AND error_code IS NULL) OR "
            "(status = 'failed' AND started_at IS NOT NULL "
            "AND finished_at IS NOT NULL AND error_code IS NOT NULL)",
            name=op.f("ck_demo_fixture_steps_status_timestamps_consistent"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["jini.demo_fixture_runs.id"],
            name=op.f("fk_demo_fixture_steps_run_id_demo_fixture_runs"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_demo_fixture_steps")),
        sa.UniqueConstraint("run_id", "step_key", name=op.f("uq_demo_fixture_steps_run_id")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_demo_fixture_steps_run_id"),
        "demo_fixture_steps",
        ["run_id"],
        unique=False,
        schema="jini",
    )
    # Le rôle est opt-in dans l'initialisation PostgreSQL. Les environnements qui
    # n'activent pas l'import de démonstration peuvent appliquer cette migration.
    op.execute("REVOKE ALL ON TABLE jini.demo_fixture_runs FROM jini_app")
    op.execute("REVOKE ALL ON TABLE jini.demo_fixture_steps FROM jini_app")
    op.execute(
        """
        DO $do$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'jini_demo_import') THEN
                GRANT SELECT, INSERT, UPDATE
                    ON TABLE jini.demo_fixture_runs, jini.demo_fixture_steps
                    TO jini_demo_import;
            END IF;
        END;
        $do$;
        """
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_jini_demo_fixture_steps_run_id"), table_name="demo_fixture_steps", schema="jini"
    )
    op.drop_table("demo_fixture_steps", schema="jini")
    op.drop_table("demo_fixture_runs", schema="jini")
