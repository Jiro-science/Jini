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
- `decision_role_rights` et `role_right_changes` (ajout seul) : droits d'un rôle accordés ou
  retirés par une décision confirmée par un fondateur ;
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
    op.create_table(
        "decision_role_rights",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("permission", sa.String(length=64), nullable=False),
        sa.Column("granted", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "role <> 'tech_admin'", name=op.f("ck_decision_role_rights_never_tech_admin")
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_decision_role_rights_decision_id_decisions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decision_role_rights")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_decision_role_rights_decision_id"),
        "decision_role_rights",
        ["decision_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "role_right_changes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("permission", sa.String(length=64), nullable=False),
        sa.Column("granted", sa.Boolean(), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role <> 'tech_admin'", name=op.f("ck_role_right_changes_never_tech_admin")
        ),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["jini.decisions.id"],
            name=op.f("fk_role_right_changes_decision_id_decisions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role_right_changes")),
        sa.UniqueConstraint("seq", name=op.f("uq_role_right_changes_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_role_right_changes_decision_id"),
        "role_right_changes",
        ["decision_id"],
        unique=False,
        schema="jini",
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.decision_role_rights FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.role_right_changes FROM jini_app")


def downgrade() -> None:
    op.drop_table("role_right_changes", schema="jini")
    op.drop_table("decision_role_rights", schema="jini")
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
