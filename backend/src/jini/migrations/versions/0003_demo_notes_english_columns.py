"""Colonnes de demo_notes en anglais (ticket #52, règle « code en anglais »).

Révision : 0003
Précédente : 0002

Renommage pur, sans perte : aucune donnée réelle n'existe à ce stade (table de démonstration,
déploiement désactivé). La descente rétablit les noms précédents.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = (
    ("libelle", "label"),
    ("montant", "amount"),
    ("devise", "currency"),
    ("montant_xaf", "amount_xaf"),
)


def upgrade() -> None:
    for old, new in COLUMNS:
        op.alter_column("demo_notes", old, new_column_name=new, schema="jini")
    op.drop_constraint("ck_demo_notes_devise_autorisee", "demo_notes", schema="jini")
    op.create_check_constraint(
        op.f("ck_demo_notes_currency_allowed"),
        "demo_notes",
        "currency IN ('XAF', 'EUR')",
        schema="jini",
    )


def downgrade() -> None:
    op.drop_constraint("ck_demo_notes_currency_allowed", "demo_notes", schema="jini")
    for old, new in COLUMNS:
        op.alter_column("demo_notes", new, new_column_name=old, schema="jini")
    op.create_check_constraint(
        op.f("ck_demo_notes_devise_autorisee"),
        "demo_notes",
        "devise IN ('XAF', 'EUR')",
        schema="jini",
    )
