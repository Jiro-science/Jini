"""Registre des décisions complet (SPEC §6.G, lot 5, #17) : forme, motifs, participants, liens.

Révision : 0036
Précédente : 0035

Que des ajouts, compatibles avec le code précédent : deux colonnes facultatives sur `decisions`,
deux tables en ajout seul.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("decisions", sa.Column("form", sa.String(length=32)), schema="jini")
    op.add_column("decisions", sa.Column("grounds", sa.Text()), schema="jini")
    op.create_check_constraint(
        op.f("ck_decisions_form_known"),
        "decisions",
        "form IS NULL OR form IN ('assembly', 'written_consultation', 'unanimous_act', "
        "'president')",
        schema="jini",
    )
    op.create_table(
        "decision_participants",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=160), nullable=True),
        sa.CheckConstraint(
            "(user_id IS NULL) <> (name IS NULL)",
            name=op.f("ck_decision_participants_account_or_name"),
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_decision_participants_decision_id_decisions"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_decision_participants_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decision_participants")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_decision_participants_decision_id"),
        "decision_participants",
        ["decision_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "decision_links",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "target_type IN ('objective', 'asset', 'signature_request', 'vault_document')",
            name=op.f("ck_decision_links_target_known"),
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_decision_links_decision_id_decisions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decision_links")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_decision_links_decision_id"),
        "decision_links",
        ["decision_id"],
        unique=False,
        schema="jini",
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.decision_participants FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.decision_links FROM jini_app")


def downgrade() -> None:
    op.drop_table("decision_links", schema="jini")
    op.drop_table("decision_participants", schema="jini")
    op.drop_constraint(op.f("ck_decisions_form_known"), "decisions", schema="jini", type_="check")
    op.drop_column("decisions", "grounds", schema="jini")
    op.drop_column("decisions", "form", schema="jini")
