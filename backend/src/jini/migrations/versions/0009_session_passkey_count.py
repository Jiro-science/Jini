"""Nombre de passkeys de la personne, relevé dans Zitadel, sur sa session (#16, ADR-0023).

Révision : 0009
Précédente : 0008

- `sessions.passkey_count` : colonne ajoutée, vide pour les sessions existantes. Compatible avec
  le code précédent, qui l'ignore. Le nouveau code tient une valeur vide pour « inconnue » : un
  rôle sensible garde alors seulement les permissions de base jusqu'à sa prochaine connexion.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("passkey_count", sa.SmallInteger()), schema="jini")
    op.create_check_constraint(
        op.f("ck_sessions_passkey_count_positive"),
        "sessions",
        "passkey_count IS NULL OR passkey_count >= 0",
        schema="jini",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_sessions_passkey_count_positive"), "sessions", schema="jini", type_="check"
    )
    op.drop_column("sessions", "passkey_count", schema="jini")
