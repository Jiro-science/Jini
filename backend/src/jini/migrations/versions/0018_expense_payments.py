"""Paiement des dépenses par la finance (SPEC §6.C).

Révision : 0018
Précédente : 0017

Nouvelle table seulement (compatible avec le code précédent), en ajout seul.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "expense_payments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("expense_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=True),
        sa.Column("reference", sa.String(length=100), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('paid', 'cancelled')", name=op.f("ck_expense_payments_kind_known")
        ),
        sa.CheckConstraint(
            "kind <> 'paid' OR paid_on IS NOT NULL",
            name=op.f("ck_expense_payments_paid_on_required"),
        ),
        sa.CheckConstraint(
            "kind <> 'cancelled' OR char_length(reason) >= 3",
            name=op.f("ck_expense_payments_reason_required"),
        ),
        sa.CheckConstraint(
            "char_length(reference) <= 100", name=op.f("ck_expense_payments_reference_length")
        ),
        sa.ForeignKeyConstraint(
            ["expense_id"],
            ["jini.expenses.id"],
            name=op.f("fk_expense_payments_expense_id_expenses"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_expense_payments_actor_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_payments")),
        sa.UniqueConstraint("expense_id", name=op.f("uq_expense_payments_expense_id")),
        schema="jini",
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.expense_payments FROM jini_app")


def downgrade() -> None:
    op.drop_table("expense_payments", schema="jini")
