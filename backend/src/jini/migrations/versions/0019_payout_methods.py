"""Moyen de remboursement des notes de frais : RIB ou mobile money (SPEC §6.C, ADR-0034).

Révision : 0019
Précédente : 0018

Nouvelle table seulement (compatible avec le code précédent), en ajout seul.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payout_methods",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("holder", sa.String(length=140), nullable=False),
        sa.Column("rib", sa.String(length=23), nullable=True),
        sa.Column("operator", sa.String(length=16), nullable=True),
        sa.Column("phone", sa.String(length=16), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('bank', 'mobile_money')", name=op.f("ck_payout_methods_kind_known")
        ),
        sa.CheckConstraint(
            "kind <> 'bank' OR (rib ~ '^[A-Z0-9]{23}$' AND operator IS NULL AND phone IS NULL)",
            name=op.f("ck_payout_methods_bank_complete"),
        ),
        sa.CheckConstraint(
            "kind <> 'mobile_money' OR (operator IN ('airtel', 'moov') "
            "AND phone ~ '^[+]241[0-9]{8,9}$' AND rib IS NULL)",
            name=op.f("ck_payout_methods_mobile_complete"),
        ),
        sa.CheckConstraint(
            "char_length(holder) BETWEEN 3 AND 140", name=op.f("ck_payout_methods_holder_length")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_payout_methods_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payout_methods")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_payout_methods_user_id"), "payout_methods", ["user_id"], schema="jini"
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.payout_methods FROM jini_app")


def downgrade() -> None:
    op.drop_index(
        op.f("ix_jini_payout_methods_user_id"), table_name="payout_methods", schema="jini"
    )
    op.drop_table("payout_methods", schema="jini")
