"""Table de démonstration demo_notes et verrouillage de la table de version Alembic.

Révision : 0001
Précédente : aucune
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Le rôle applicatif n'a rien à faire sur la table de version des migrations.
ROLE_APPLICATIF = "jini_app"


def upgrade() -> None:
    op.execute(f"REVOKE ALL ON TABLE jini.alembic_version FROM {ROLE_APPLICATIF}")
    op.create_table(
        "demo_notes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("libelle", sa.String(length=200), nullable=False),
        sa.Column("montant", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("devise", sa.String(length=3), nullable=False),
        sa.Column("montant_xaf", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("devise IN ('XAF', 'EUR')", name=op.f("ck_demo_notes_devise_autorisee")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_demo_notes")),
        schema="jini",
    )


def downgrade() -> None:
    op.drop_table("demo_notes", schema="jini")
