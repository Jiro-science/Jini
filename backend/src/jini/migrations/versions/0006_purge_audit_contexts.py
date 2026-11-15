"""Purge des adresses IP et appareils de l'audit à 12 mois (ADR-0010, SPEC §11.3, ticket #49).

Révision : 0006
Précédente : 0005

Les contextes d'audit (adresse IP, appareil) vivent hors de la chaîne : le rôle de purge reçoit
SELECT et DELETE sur cette seule table. La chaîne (`audit_events`) reste intouchable.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("GRANT SELECT, DELETE ON TABLE jini.audit_event_contexts TO jini_purge")


def downgrade() -> None:
    op.execute("REVOKE ALL ON TABLE jini.audit_event_contexts FROM jini_purge")
