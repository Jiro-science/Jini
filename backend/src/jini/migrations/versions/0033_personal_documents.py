"""Documents personnels du coffre-fort, droits des rôles par décision.

Révision : 0033
Précédente : 0032

Porteur, 18/11/2026 : « les infos personnelles doivent le rester » ; « des trucs scalables qui
peuvent supporter l'évolution ». Que des ajouts ou des élargissements, compatibles avec le code
précédent :
- `vault_documents.concerns_user_id` : la personne concernée par un document personnel ; la
  catégorie `employment_contract` ;
- `vault_documents.sensitive` : un document sensible n'est jamais ouvert à tous (vrai par défaut,
  aussi pour les documents déjà rangés) ;
Retour arrière : les colonnes et tables ajoutées sont retirées ; un contrat de travail rangé
entre-temps passe en catégorie `other` (le code précédent ne connaît pas la catégorie).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_CATEGORIES = (
    "category IN ('statutes', 'shareholders_agreement', 'rccm', 'contract', 'insurance', "
    "'official_id', 'other')"
)
NEW_CATEGORIES = (
    "category IN ('statutes', 'shareholders_agreement', 'rccm', 'contract', 'insurance', "
    "'employment_contract', 'official_id', 'other')"
)


def _categories(condition: str) -> None:
    name = op.f("ck_vault_documents_category_known")
    op.drop_constraint(name, "vault_documents", schema="jini", type_="check")
    op.create_check_constraint(name, "vault_documents", condition, schema="jini")


def upgrade() -> None:
    op.add_column(
        "vault_documents", sa.Column("concerns_user_id", sa.Uuid(), nullable=True), schema="jini"
    )
    op.create_foreign_key(
        op.f("fk_vault_documents_concerns_user_id_users"),
        "vault_documents",
        "users",
        ["concerns_user_id"],
        ["id"],
        source_schema="jini",
        referent_schema="jini",
    )
    # Prudent : tout document déjà rangé est sensible (jamais ouvert à tous).
    op.add_column(
        "vault_documents",
        sa.Column("sensitive", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        schema="jini",
    )
    _categories(NEW_CATEGORIES)


def downgrade() -> None:
    # La table est en ajout seul pour l'application ; la migration (rôle propriétaire) la
    # ramène à une catégorie connue du code précédent.
    op.execute(
        "UPDATE jini.vault_documents SET category = 'other' WHERE category = 'employment_contract'"
    )
    _categories(OLD_CATEGORIES)
    op.drop_constraint(
        op.f("fk_vault_documents_concerns_user_id_users"),
        "vault_documents",
        schema="jini",
        type_="foreignkey",
    )
    op.drop_column("vault_documents", "concerns_user_id", schema="jini")
    op.drop_column("vault_documents", "sensitive", schema="jini")
