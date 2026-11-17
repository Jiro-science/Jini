"""Registre des décisions minimal ; levée ou annulation d'un mouvement suspendu (#17, §5.2).

Révision : 0014
Précédente : 0013

- `decisions` et `decision_confirmations` : nouvelles tables en ajout seul.
- `capital_movement_events.kind` : admet aussi `lifted` et `cancelled` (contrainte élargie, rien
  n'est détruit). Le code précédent n'écrit jamais ces valeurs : compatible.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = "kind IN ('validated', 'rejected', 'opposed', 'effective')"
NEW_KINDS = "kind IN ('validated', 'rejected', 'opposed', 'lifted', 'cancelled', 'effective')"
KIND_CHECK = "ck_capital_movement_events_kind_known"


def upgrade() -> None:
    op.create_table(
        "decisions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("decided_on", sa.Date(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=True),
        sa.Column("capital_movement_id", sa.Uuid(), nullable=True),
        sa.Column("capital_outcome", sa.String(length=8), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(title) BETWEEN 3 AND 200", name=op.f("ck_decisions_title_length")
        ),
        sa.CheckConstraint(
            "char_length(summary) BETWEEN 3 AND 2000", name=op.f("ck_decisions_summary_length")
        ),
        sa.CheckConstraint(
            "capital_outcome IS NULL OR capital_outcome IN ('lift', 'cancel')",
            name=op.f("ck_decisions_capital_outcome_known"),
        ),
        sa.CheckConstraint(
            "(capital_movement_id IS NULL) = (capital_outcome IS NULL)",
            name=op.f("ck_decisions_capital_effect_complete"),
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_decisions_file_id_files")
        ),
        sa.ForeignKeyConstraint(
            ["capital_movement_id"],
            ["jini.capital_movements.id"],
            name=op.f("fk_decisions_capital_movement_id_capital_movements"),
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"], ["jini.users.id"], name=op.f("fk_decisions_recorded_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decisions")),
        schema="jini",
    )
    op.create_table(
        "decision_confirmations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("confirmed_by", sa.Uuid(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_decision_confirmations_decision_id_decisions"),
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by"],
            ["jini.users.id"],
            name=op.f("fk_decision_confirmations_confirmed_by_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decision_confirmations")),
        sa.UniqueConstraint("decision_id", name=op.f("uq_decision_confirmations_decision_id")),
        schema="jini",
    )
    op.drop_constraint(op.f(KIND_CHECK), "capital_movement_events", schema="jini", type_="check")
    op.create_check_constraint(
        op.f(KIND_CHECK), "capital_movement_events", NEW_KINDS, schema="jini"
    )
    # Écrits en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.decisions FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.decision_confirmations FROM jini_app")


def downgrade() -> None:
    op.drop_constraint(op.f(KIND_CHECK), "capital_movement_events", schema="jini", type_="check")
    op.create_check_constraint(
        op.f(KIND_CHECK), "capital_movement_events", OLD_KINDS, schema="jini"
    )
    op.drop_table("decision_confirmations", schema="jini")
    op.drop_table("decisions", schema="jini")
