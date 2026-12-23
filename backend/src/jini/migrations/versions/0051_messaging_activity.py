"""Messagerie, étape F3 (#210) : fil d'activité.

Le fil se déduit des tables existantes. Il ne manquait que deux dates :
- `message_reactions.reacted_at` : quand la réaction a été posée (vide pour les anciennes, qui
  n'entrent pas dans le fil) ;
- `messaging_preferences.activity_read_at` : repère « lu jusqu'à » de la personne.

Colonnes ajoutées : la version précédente du code continue de marcher.

Revision ID: 0051
Revises: 0050
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "message_reactions", sa.Column("reacted_at", sa.DateTime(timezone=True)), schema="jini"
    )
    op.add_column(
        "messaging_preferences",
        sa.Column("activity_read_at", sa.DateTime(timezone=True)),
        schema="jini",
    )


def downgrade() -> None:
    op.drop_column("messaging_preferences", "activity_read_at", schema="jini")
    op.drop_column("message_reactions", "reacted_at", schema="jini")
