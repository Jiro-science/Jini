"""Journal d'audit chaîné (ticket #13) : audit_events en ajout seul, contexte hors chaîne.

Révision : 0004
Précédente : 0003

- `audit_events` : le rôle applicatif n'a que SELECT et INSERT (ni UPDATE, ni DELETE, ni
  TRUNCATE) ; une écriture existante ne peut être ni modifiée ni effacée par l'application.
- `audit_event_contexts` : adresse IP et appareil, hors de la chaîne ; SELECT et INSERT pour
  l'application ; la purge à 12 mois viendra avec le ticket #49 (rôle de purge, ADR-0010).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("chain", sa.String(length=32), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("category", sa.String(length=16), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column("before", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("previous_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("hash", sa.LargeBinary(length=32), nullable=False),
        sa.CheckConstraint("sequence > 0", name=op.f("ck_audit_events_sequence_positive")),
        sa.CheckConstraint(
            "category IN ('business', 'security')", name=op.f("ck_audit_events_category_known")
        ),
        sa.CheckConstraint("octet_length(hash) = 32", name=op.f("ck_audit_events_hash_length")),
        sa.CheckConstraint(
            "octet_length(previous_hash) = 32",
            name=op.f("ck_audit_events_previous_hash_length"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
        sa.UniqueConstraint("chain", "sequence", name=op.f("uq_audit_events_chain_sequence")),
        sa.UniqueConstraint("hash", name=op.f("uq_audit_events_hash")),
        schema="jini",
    )
    op.create_table(
        "audit_event_contexts",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["jini.audit_events.id"],
            name=op.f("fk_audit_event_contexts_event_id_audit_events"),
        ),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_audit_event_contexts")),
        schema="jini",
    )
    # Ajout seul pour l'application : les privilèges par défaut donnent aussi UPDATE, on le retire.
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.audit_events FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.audit_event_contexts FROM jini_app")


def downgrade() -> None:
    op.drop_table("audit_event_contexts", schema="jini")
    op.drop_table("audit_events", schema="jini")
