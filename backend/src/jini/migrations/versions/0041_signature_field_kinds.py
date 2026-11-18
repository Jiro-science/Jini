"""Signature : nouveaux types de champs (adresse, nombre, montant, téléphone, numéro, nom,
mail, date).

Révision : 0041
Précédente : 0040
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NAME = "ck_signature_fields_kind_known"
_OLD = "kind IN ('text', 'date', 'checkbox', 'mention')"
_NEW = (
    "kind IN ('text', 'date', 'checkbox', 'mention', 'address', 'number', 'phone', "
    "'id_number', 'full_name', 'email', 'signing_date', 'amount')"
)


def upgrade() -> None:
    op.drop_constraint(op.f(_NAME), "signature_fields", schema="jini", type_="check")
    op.create_check_constraint(op.f(_NAME), "signature_fields", _NEW, schema="jini")


def downgrade() -> None:
    # Retour arrière possible seulement sans champ des nouveaux types (rien ne s'efface).
    op.drop_constraint(op.f(_NAME), "signature_fields", schema="jini", type_="check")
    op.create_check_constraint(op.f(_NAME), "signature_fields", _OLD, schema="jini")
