"""Suivi des signalements sans réponse : rappel, puis remontée (SPEC §4.4, ADR-0032).

Révision : 0017
Précédente : 0016

Nouvelle table seulement (compatible avec le code précédent), en ajout seul.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "report_reminders",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "stage IN ('reminder', 'escalation')", name=op.f("ck_report_reminders_stage_known")
        ),
        sa.ForeignKeyConstraint(
            ["report_id"], ["jini.reports.id"], name=op.f("fk_report_reminders_report_id_reports")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_report_reminders")),
        sa.UniqueConstraint("report_id", "stage", name=op.f("uq_report_reminders_report_id")),
        schema="jini",
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.report_reminders FROM jini_app")


def downgrade() -> None:
    op.drop_table("report_reminders", schema="jini")
