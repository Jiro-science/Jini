"""Deux couleurs d'équipe de plus : orange et bleu-vert (porteur, 23/12/2026).

La liste s'élargit, aucune donnée ne change. Au retour arrière, une équipe qui a pris une de ces
couleurs revient au vert, la couleur par défaut : l'ancienne contrainte la refuserait.

Revision ID: 0055
Revises: 0054
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0055"
down_revision: str | None = "0054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "ck_message_teams_color_known"
FIVE = "color IN ('green', 'amber', 'blue', 'purple', 'navy')"
SEVEN = "color IN ('green', 'amber', 'blue', 'purple', 'orange', 'teal', 'navy')"


def _replace(condition: str) -> None:
    op.drop_constraint(op.f(NAME), "message_teams", schema="jini", type_="check")
    op.create_check_constraint(op.f(NAME), "message_teams", condition, schema="jini")


def upgrade() -> None:
    _replace(SEVEN)


def downgrade() -> None:
    op.execute("UPDATE jini.message_teams SET color = 'green' WHERE color IN ('orange', 'teal')")
    _replace(FIVE)
