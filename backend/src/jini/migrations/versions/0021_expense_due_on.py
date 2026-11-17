"""Dépenses à venir : échéance de paiement (SPEC §6.C).

Révision : 0021
Précédente : 0020

Ajout d'une colonne facultative (compatible avec le code précédent, qui l'ignore).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("expenses", sa.Column("due_on", sa.Date(), nullable=True), schema="jini")
    op.create_check_constraint(
        op.f("ck_expenses_due_after_spent"),
        "expenses",
        "due_on IS NULL OR due_on >= spent_on",
        schema="jini",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_expenses_due_after_spent"), "expenses", schema="jini")
    op.drop_column("expenses", "due_on", schema="jini")
