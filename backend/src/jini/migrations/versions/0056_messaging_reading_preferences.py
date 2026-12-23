"""Préférences de la messagerie dans le compte (porteur, 23/12/2026).

Des colonnes de plus dans `messaging_preferences`, une ligne par personne : touche Entrée, densité,
ouverture d'une conversation, aperçu, heure, sections repliées. Chacune a sa valeur habituelle :
l'ancien code, qui ne les connaît pas, continue d'écrire dans la table. Au retour arrière, ces
choix sont perdus et l'affichage redevient celui d'origine ; « Vu » et le statut restent.

Revision ID: 0056
Revises: 0055
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0056"
down_revision: str | None = "0055"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "messaging_preferences"
CHECKS = {
    "density_known": "density IN ('airy', 'compact')",
    "opening_known": "opening IN ('last_read', 'newest')",
    "folded_known": "folded <@ ARRAY['quick', 'favorites', 'talks']::varchar[]",
}


def upgrade() -> None:
    columns: list[sa.Column[object]] = [
        sa.Column("enter_sends", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("density", sa.String(10), server_default=sa.text("'airy'"), nullable=False),
        sa.Column("opening", sa.String(10), server_default=sa.text("'last_read'"), nullable=False),
        sa.Column("show_excerpt", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("show_time", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "folded", sa.ARRAY(sa.String(10)), server_default=sa.text("'{}'"), nullable=False
        ),
    ]
    for column in columns:
        op.add_column(TABLE, column, schema="jini")
    for name, condition in CHECKS.items():
        op.create_check_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, condition, schema="jini")


def downgrade() -> None:
    for name in CHECKS:
        op.drop_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, schema="jini", type_="check")
    for column in ("folded", "show_time", "show_excerpt", "opening", "density", "enter_sends"):
        op.drop_column(TABLE, column, schema="jini")
