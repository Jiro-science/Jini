"""Circuits réglables, public des documents du coffre-fort, adresse dédiée de la notice.

Révision : 0032
Précédente : 0031

Porteur, 18/11/2026 : « beaucoup plus de choses paramétrables ». Que des ajouts ou des
élargissements, compatibles avec le code précédent :
- `circuit_rule_changes` (ajout seul) : réglage de chaque circuit de validation ;
- `vault_audiences` (ajout seul) et `vault_documents.audience_set` : public d'un document ;
- les événements des circuits admettent un visa (`endorsed`) ;
- `setting_changes.value` passe de 32 à 120 caractères (adresse mail).
Retour arrière : les visas sont supprimés (le mouvement redevient « proposé »), la colonne
élargie le reste (sans effet sur le code précédent).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = "kind IN ('validated', 'rejected', 'opposed', 'lifted', 'cancelled', 'effective')"
NEW_KINDS = (
    "kind IN ('endorsed', 'validated', 'rejected', 'opposed', 'lifted', 'cancelled', 'effective')"
)
EVENT_TABLES = ("capital_movement_events", "statutory_change_events", "dividend_events")


def _kinds(condition: str) -> None:
    for table in EVENT_TABLES:
        name = op.f(f"ck_{table}_kind_known")
        op.drop_constraint(name, table, schema="jini", type_="check")
        op.create_check_constraint(name, table, condition, schema="jini")


def _value_length(condition: str) -> None:
    name = op.f("ck_setting_changes_value_length")
    op.drop_constraint(name, "setting_changes", schema="jini", type_="check")
    op.create_check_constraint(name, "setting_changes", condition, schema="jini")


def upgrade() -> None:
    op.create_table(
        "circuit_rule_changes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("circuit", sa.String(length=32), nullable=False),
        sa.Column("config", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "circuit IN ('expense', 'capital')", name=op.f("ck_circuit_rule_changes_circuit_known")
        ),
        sa.CheckConstraint(
            "char_length(config) <= 2000", name=op.f("ck_circuit_rule_changes_config_length")
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_circuit_rule_changes_rationale_required")
        ),
        sa.ForeignKeyConstraint(
            ["changed_by"], ["jini.users.id"], name=op.f("fk_circuit_rule_changes_changed_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_circuit_rule_changes")),
        sa.UniqueConstraint("seq", name=op.f("uq_circuit_rule_changes_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_circuit_rule_changes_circuit"),
        "circuit_rule_changes",
        ["circuit"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "vault_audiences",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=True),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "role IS NULL OR role IN ('all', 'president', 'general_manager', 'finance', "
            "'department_head', 'employee', 'founder', 'external_shareholder')",
            name=op.f("ck_vault_audiences_role_known"),
        ),
        sa.CheckConstraint(
            "(role IS NOT NULL)::int + (department_id IS NOT NULL)::int "
            "+ (user_id IS NOT NULL)::int = 1",
            name=op.f("ck_vault_audiences_one_target"),
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["jini.departments.id"],
            name=op.f("fk_vault_audiences_department_id_departments"),
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["jini.vault_documents.id"],
            name=op.f("fk_vault_audiences_document_id_vault_documents"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_vault_audiences_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vault_audiences")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_vault_audiences_document_id"),
        "vault_audiences",
        ["document_id"],
        unique=False,
        schema="jini",
    )
    op.add_column(
        "vault_documents",
        sa.Column("audience_set", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        schema="jini",
    )
    op.alter_column(
        "setting_changes",
        "value",
        existing_type=sa.VARCHAR(length=32),
        type_=sa.String(length=120),
        existing_nullable=False,
        schema="jini",
    )
    _value_length("char_length(value) BETWEEN 1 AND 120")
    _kinds(NEW_KINDS)
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.circuit_rule_changes FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.vault_audiences FROM jini_app")


def downgrade() -> None:
    # Les visas ne passeraient plus la contrainte : le mouvement redevient « proposé ».
    op.execute("DELETE FROM jini.capital_movement_events WHERE kind = 'endorsed'")
    op.execute("DELETE FROM jini.statutory_change_events WHERE kind = 'endorsed'")
    op.execute("DELETE FROM jini.dividend_events WHERE kind = 'endorsed'")
    _kinds(OLD_KINDS)
    op.drop_column("vault_documents", "audience_set", schema="jini")
    op.drop_table("vault_audiences", schema="jini")
    op.drop_table("circuit_rule_changes", schema="jini")
