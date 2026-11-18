"""Patrimoine (SPEC §6.E, lot 4), objectifs (§6.G, lot 5) et fin d'une qualité par décision.

Révision : 0029
Précédente : 0028

Nouvelles tables en ajout seul ; les contraintes de `decision_appointments` admettent en plus
`end_capacity` (élargissement : le code précédent reste compatible). ADR-0040.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KIND = "kind IN ('appoint', 'end_function', 'grant_capacity')"
NEW_KIND = "kind IN ('appoint', 'end_function', 'grant_capacity', 'end_capacity')"
OLD_TARGET = (
    "(kind = 'grant_capacity') = (capacity IS NOT NULL) "
    "AND (kind = 'grant_capacity') = (function IS NULL)"
)
NEW_TARGET = (
    "(kind IN ('grant_capacity', 'end_capacity')) = (capacity IS NOT NULL) "
    "AND (kind IN ('grant_capacity', 'end_capacity')) = (function IS NULL)"
)


def _constraints(kind: str, target: str) -> None:
    for name in ("ck_decision_appointments_kind_known", "ck_decision_appointments_target_once"):
        op.drop_constraint(op.f(name), "decision_appointments", schema="jini", type_="check")
    op.create_check_constraint(
        op.f("ck_decision_appointments_kind_known"), "decision_appointments", kind, schema="jini"
    )
    op.create_check_constraint(
        op.f("ck_decision_appointments_target_once"),
        "decision_appointments",
        target,
        schema="jini",
    )


def upgrade() -> None:
    _constraints(NEW_KIND, NEW_TARGET)
    op.create_table(
        "assets",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=60), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("origin", sa.String(length=32), nullable=False),
        sa.Column("value_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("acquired_on", sa.Date(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("expense_id", sa.Uuid(), nullable=True),
        sa.Column("capital_movement_id", sa.Uuid(), nullable=True),
        sa.Column("declared_by", sa.Uuid(), nullable=False),
        sa.Column("declared_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(origin = 'in_kind_contribution') = (capital_movement_id IS NOT NULL)",
            name=op.f("ck_assets_in_kind_linked"),
        ),
        sa.CheckConstraint(
            "(origin = 'purchase') = (expense_id IS NOT NULL)",
            name=op.f("ck_assets_purchase_linked"),
        ),
        sa.CheckConstraint(
            "origin IN ('purchase', 'donation', 'in_kind_contribution')",
            name=op.f("ck_assets_origin_known"),
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 2 AND 120", name=op.f("ck_assets_name_length")
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_assets_rationale_required")
        ),
        sa.CheckConstraint("value_xaf >= 0", name=op.f("ck_assets_value_positive")),
        sa.ForeignKeyConstraint(
            ["capital_movement_id"],
            ["jini.capital_movements.id"],
            name=op.f("fk_assets_capital_movement_id_capital_movements"),
        ),
        sa.ForeignKeyConstraint(
            ["declared_by"], ["jini.users.id"], name=op.f("fk_assets_declared_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["jini.departments.id"],
            name=op.f("fk_assets_department_id_departments"),
        ),
        sa.ForeignKeyConstraint(
            ["expense_id"], ["jini.expenses.id"], name=op.f("fk_assets_expense_id_expenses")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assets")),
        sa.UniqueConstraint("capital_movement_id", name=op.f("uq_assets_capital_movement_id")),
        sa.UniqueConstraint("expense_id", name=op.f("uq_assets_expense_id")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_assets_department_id"),
        "assets",
        ["department_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "asset_assignments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_asset_assignments_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["asset_id"], ["jini.assets.id"], name=op.f("fk_asset_assignments_asset_id_assets")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_asset_assignments_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_asset_assignments")),
        sa.UniqueConstraint("seq", name=op.f("uq_asset_assignments_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_asset_assignments_asset_id"),
        "asset_assignments",
        ["asset_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_asset_assignments_user_id"),
        "asset_assignments",
        ["user_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "asset_confirmations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("confirmed_by", sa.Uuid(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["asset_id"], ["jini.assets.id"], name=op.f("fk_asset_confirmations_asset_id_assets")
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by"],
            ["jini.users.id"],
            name=op.f("fk_asset_confirmations_confirmed_by_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_asset_confirmations")),
        sa.UniqueConstraint("asset_id", name=op.f("uq_asset_confirmations_asset_id")),
        schema="jini",
    )
    op.create_table(
        "asset_files",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["asset_id"], ["jini.assets.id"], name=op.f("fk_asset_files_asset_id_assets")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_asset_files_file_id_files")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_asset_files")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_asset_files_asset_id"),
        "asset_files",
        ["asset_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "asset_states",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "state IN ('new', 'good', 'needs_repair', 'out_of_service', 'sold')",
            name=op.f("ck_asset_states_state_known"),
        ),
        sa.CheckConstraint(
            "state NOT IN ('out_of_service', 'sold') OR char_length(reason) >= 3",
            name=op.f("ck_asset_states_reason_required"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_asset_states_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["asset_id"], ["jini.assets.id"], name=op.f("fk_asset_states_asset_id_assets")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_asset_states")),
        sa.UniqueConstraint("seq", name=op.f("uq_asset_states_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_asset_states_asset_id"),
        "asset_states",
        ["asset_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "objectives",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("confidentiality", sa.String(length=32), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "confidentiality IN ('all', 'management_and_shareholders', 'founders')",
            name=op.f("ck_objectives_confidentiality_known"),
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_objectives_rationale_required")
        ),
        sa.CheckConstraint(
            "char_length(title) BETWEEN 3 AND 200", name=op.f("ck_objectives_title_length")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_objectives_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["jini.users.id"], name=op.f("fk_objectives_owner_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_objectives")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_objectives_owner_id"), "objectives", ["owner_id"], unique=False, schema="jini"
    )
    op.create_table(
        "objective_departments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("objective_id", sa.Uuid(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["jini.departments.id"],
            name=op.f("fk_objective_departments_department_id_departments"),
        ),
        sa.ForeignKeyConstraint(
            ["objective_id"],
            ["jini.objectives.id"],
            name=op.f("fk_objective_departments_objective_id_objectives"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_objective_departments")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_objective_departments_objective_id"),
        "objective_departments",
        ["objective_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "objective_items",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("objective_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(title) BETWEEN 3 AND 200", name=op.f("ck_objective_items_title_length")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_objective_items_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["objective_id"],
            ["jini.objectives.id"],
            name=op.f("fk_objective_items_objective_id_objectives"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_objective_items")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_objective_items_objective_id"),
        "objective_items",
        ["objective_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "objective_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("objective_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("field", sa.String(length=16), nullable=False),
        sa.Column("value", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(field = 'status' AND value IN "
            "('to_do', 'in_progress', 'blocked', 'achieved', 'abandoned')) "
            "OR (field = 'priority' AND item_id IS NULL AND value IN "
            "('low', 'medium', 'high', 'urgent'))",
            name=op.f("ck_objective_events_value_known"),
        ),
        sa.CheckConstraint(
            "field IN ('status', 'priority')", name=op.f("ck_objective_events_field_known")
        ),
        sa.CheckConstraint(
            "value <> 'abandoned' OR char_length(reason) >= 3",
            name=op.f("ck_objective_events_abandon_reason_required"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_objective_events_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["jini.objective_items.id"],
            name=op.f("fk_objective_events_item_id_objective_items"),
        ),
        sa.ForeignKeyConstraint(
            ["objective_id"],
            ["jini.objectives.id"],
            name=op.f("fk_objective_events_objective_id_objectives"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_objective_events")),
        sa.UniqueConstraint("seq", name=op.f("uq_objective_events_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_objective_events_objective_id"),
        "objective_events",
        ["objective_id"],
        unique=False,
        schema="jini",
    )
    # Écrit en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.assets FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.asset_states FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.asset_assignments FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.asset_files FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.asset_confirmations FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.objectives FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.objective_departments FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.objective_items FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.objective_events FROM jini_app")


def downgrade() -> None:
    op.drop_table("objective_events", schema="jini")
    op.drop_table("objective_items", schema="jini")
    op.drop_table("objective_departments", schema="jini")
    op.drop_table("objectives", schema="jini")
    op.drop_table("asset_confirmations", schema="jini")
    op.drop_table("asset_files", schema="jini")
    op.drop_table("asset_assignments", schema="jini")
    op.drop_table("asset_states", schema="jini")
    op.drop_table("assets", schema="jini")
    # Retour arrière : les fins de qualité inscrites ne passeraient plus la contrainte.
    op.execute("DELETE FROM jini.decision_appointments WHERE kind = 'end_capacity'")
    _constraints(OLD_KIND, OLD_TARGET)
