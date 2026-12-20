"""Champs posés sur le document et signature dessinée (SPEC §6.H, ADR-0047).

Révision : 0039
Précédente : 0038

`signature_fields` reçoit une place facultative (page et rectangle en fractions de la page), le
type « signature », des types contrôlés (montant, téléphone, adresse…) et ceux que Jini écrit
(nom, mail, date). Une valeur peut porter le tracé d'une signature : 8 000 caractères au lieu de
200 ; `policies` garde la limite de 200 pour les autres champs. Compatible avec le code précédent.
Le retour arrière n'est possible que sans champ des nouveaux types (rien ne s'efface).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLACE = ("page", "x", "y", "width", "height")
PLACED = (
    "num_nulls(page, x, y, width, height) IN (0, 5) AND page >= 1 AND x >= 0 AND y >= 0 "
    "AND width > 0 AND height > 0 AND x + width <= 1 AND y + height <= 1"
)


def _check(table: str, name: str, condition: str) -> None:
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition, schema="jini")


def _drop(table: str, name: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check", schema="jini")


def upgrade() -> None:
    op.add_column("signature_fields", sa.Column("page", sa.Integer()), schema="jini")
    for column in PLACE[1:]:
        op.add_column("signature_fields", sa.Column(column, sa.Numeric(6, 5)), schema="jini")
    _check("signature_fields", "place", PLACED)
    _drop("signature_fields", "kind_known")
    _check(
        "signature_fields",
        "kind_known",
        "kind IN ('text', 'date', 'checkbox', 'mention', 'signature', 'address', 'number', "
        "'amount', 'phone', 'id_number', 'full_name', 'email', 'signing_date')",
    )
    _drop("signature_field_values", "value_length")
    _check("signature_field_values", "value_length", "char_length(value) <= 8000")


def downgrade() -> None:
    _drop("signature_field_values", "value_length")
    _check("signature_field_values", "value_length", "char_length(value) <= 200")
    _drop("signature_fields", "kind_known")
    _check("signature_fields", "kind_known", "kind IN ('text', 'date', 'checkbox', 'mention')")
    _drop("signature_fields", "place")
    for column in reversed(PLACE):
        op.drop_column("signature_fields", column, schema="jini")
