"""Retirer sa réponse à un sondage (porteur, 23/12/2026).

`option_id` devient facultatif : vide, la réponse est retirée (l'application n'a pas le droit de
supprimer une ligne, RG-03). L'ancien code lit ces lignes sans erreur et ne les compte pas. Au
retour arrière, les réponses retirées, qui ne disent plus rien, sont ôtées.

Revision ID: 0058
Revises: 0057
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0058"
down_revision: str | None = "0057"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("message_poll_votes", "option_id", nullable=True, schema="jini")


def downgrade() -> None:
    op.execute("DELETE FROM jini.message_poll_votes WHERE option_id IS NULL")
    op.alter_column("message_poll_votes", "option_id", nullable=False, schema="jini")
