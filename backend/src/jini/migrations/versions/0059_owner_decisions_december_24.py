"""Dépense annulée par son auteur, correction liée d'une distribution (RG-51, RG-52).

Une valeur admise de plus et deux colonnes facultatives : aucune donnée ne change. L'ancien code
ignore l'annulation (la dépense redevient à valider, jamais payée d'office) et la correction. Au
retour arrière, une annulation devient un refus, avec le même motif et le même auteur ; le lien
des corrections de dividendes est perdu, les distributions restent.

Revision ID: 0059
Revises: 0058
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0059"
down_revision: str | None = "0058"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KIND = "ck_expense_events_kind_known"
DIVIDENDS = "dividend_distributions"


def _kinds(condition: str) -> None:
    op.drop_constraint(op.f(KIND), "expense_events", schema="jini", type_="check")
    op.create_check_constraint(op.f(KIND), "expense_events", condition, schema="jini")


def upgrade() -> None:
    _kinds("kind IN ('approved', 'rejected', 'cancelled')")
    op.add_column(DIVIDENDS, sa.Column("corrects_id", sa.Uuid(), nullable=True), schema="jini")
    op.add_column(
        DIVIDENDS, sa.Column("correction_reason", sa.Text(), nullable=True), schema="jini"
    )
    op.create_foreign_key(
        "fk_dividend_distributions_corrects",
        DIVIDENDS,
        DIVIDENDS,
        ["corrects_id"],
        ["id"],
        source_schema="jini",
        referent_schema="jini",
    )
    op.create_index(
        op.f("ix_jini_dividend_distributions_corrects_id"),
        DIVIDENDS,
        ["corrects_id"],
        schema="jini",
    )
    op.create_check_constraint(
        op.f("ck_dividend_distributions_correction_whole"),
        DIVIDENDS,
        "(corrects_id IS NULL) = (correction_reason IS NULL) AND corrects_id <> id "
        "AND char_length(correction_reason) BETWEEN 3 AND 500",
        schema="jini",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_dividend_distributions_correction_whole"), DIVIDENDS, schema="jini", type_="check"
    )
    op.drop_index(
        op.f("ix_jini_dividend_distributions_corrects_id"), table_name=DIVIDENDS, schema="jini"
    )
    op.drop_constraint(
        "fk_dividend_distributions_corrects", DIVIDENDS, schema="jini", type_="foreignkey"
    )
    op.drop_column(DIVIDENDS, "correction_reason", schema="jini")
    op.drop_column(DIVIDENDS, "corrects_id", schema="jini")
    op.execute("UPDATE jini.expense_events SET kind = 'rejected' WHERE kind = 'cancelled'")
    _kinds("kind IN ('approved', 'rejected')")
