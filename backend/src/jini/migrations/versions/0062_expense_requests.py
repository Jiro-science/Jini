"""Demandes de dépense, bénéficiaires extérieurs et règle du budget dépassé (SPEC §5.3, §6.C,
ADR-0066, #249).

Huit tables en ajout seul et des colonnes facultatives : l'ancien code les ignore. Une dépense
déjà saisie garde son circuit (`over_budget` faux) ; au retour arrière, une dépense liée à une
demande redevient une dépense à valider, et un reste d'avance rendu une correction à décider.

Revision ID: 0062
Revises: 0061
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0062"
down_revision: str | None = "0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "external_payees",
    "external_payee_methods",
    "external_payee_events",
    "expense_requests",
    "expense_request_installments",
    "expense_request_files",
    "expense_request_events",
    "expense_request_reminders",
)
# Colonnes ajoutées aux tables existantes, avec leur contrainte de valeurs.
CHECKS = (
    ("expense_payments", "means_known", "means IN ('transfer', 'mobile_money', 'card', 'cash')"),
    ("expense_corrections", "return_lowers", "returned_on IS NULL OR difference_xaf < 0"),
    ("expense_corrections", "reference_length", "char_length(reference) <= 100"),
)
COLUMNS = (
    ("expenses", "purchase_on"),
    ("expenses", "conflict_id"),
    ("expenses", "beneficiary_id"),
    ("expenses", "request_id"),
    ("expenses", "over_budget"),
    ("expense_payments", "means"),
    ("expense_corrections", "returned_on"),
    ("expense_corrections", "reference"),
)


def upgrade() -> None:
    op.create_table(
        "external_payees",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("contact", sa.String(length=140), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('company', 'person')", name=op.f("ck_external_payees_kind_known")
        ),
        sa.CheckConstraint(
            "char_length(contact) BETWEEN 3 AND 140", name=op.f("ck_external_payees_contact_length")
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 2 AND 140", name=op.f("ck_external_payees_name_length")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_external_payees_created_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_external_payees")),
        schema="jini",
    )
    op.create_table(
        "external_payee_methods",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("payee_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("holder", sa.String(length=140), nullable=False),
        sa.Column("rib", sa.String(length=23), nullable=True),
        sa.Column("operator", sa.String(length=16), nullable=True),
        sa.Column("phone", sa.String(length=16), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind <> 'bank' OR (rib ~ '^[A-Z0-9]{23}$' AND operator IS NULL AND phone IS NULL)",
            name=op.f("ck_external_payee_methods_bank_complete"),
        ),
        sa.CheckConstraint(
            "kind <> 'mobile_money' OR (operator IN ('airtel', 'moov') "
            "AND phone ~ '^[+]241[0-9]{8,9}$' AND rib IS NULL)",
            name=op.f("ck_external_payee_methods_mobile_complete"),
        ),
        sa.CheckConstraint(
            "kind IN ('bank', 'mobile_money')", name=op.f("ck_external_payee_methods_kind_known")
        ),
        sa.CheckConstraint(
            "char_length(holder) BETWEEN 3 AND 140",
            name=op.f("ck_external_payee_methods_holder_length"),
        ),
        sa.ForeignKeyConstraint(
            ["payee_id"],
            ["jini.external_payees.id"],
            name=op.f("fk_external_payee_methods_payee_id_external_payees"),
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"],
            ["jini.users.id"],
            name=op.f("fk_external_payee_methods_recorded_by_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_external_payee_methods")),
        sa.UniqueConstraint("seq", name=op.f("uq_external_payee_methods_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_external_payee_methods_payee_id"),
        "external_payee_methods",
        ["payee_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "expense_requests",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("amount_original", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("amount_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("circuit_amount_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("wanted_on", sa.Date(), nullable=False),
        sa.Column("funding", sa.String(length=16), nullable=False),
        sa.Column("beneficiary_id", sa.Uuid(), nullable=True),
        sa.Column("payee_id", sa.Uuid(), nullable=True),
        sa.Column("conflict_id", sa.Uuid(), nullable=True),
        sa.Column("conflict_reason", sa.String(length=200), nullable=True),
        sa.Column("objective_id", sa.Uuid(), nullable=True),
        sa.Column("program_id", sa.Uuid(), nullable=True),
        sa.Column("phase_id", sa.Uuid(), nullable=True),
        sa.Column("periodicity", sa.String(length=16), nullable=True),
        sa.Column("durable", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("surplus_of_id", sa.Uuid(), nullable=True),
        sa.Column("linked_to_id", sa.Uuid(), nullable=True),
        sa.Column("over_budget", sa.Boolean(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "currency IN ('XAF', 'EUR')", name=op.f("ck_expense_requests_currency_known")
        ),
        sa.CheckConstraint(
            "funding IN ('company', 'advance', 'refund')",
            name=op.f("ck_expense_requests_funding_known"),
        ),
        sa.CheckConstraint(
            "periodicity IN ('monthly', 'quarterly', 'yearly')",
            name=op.f("ck_expense_requests_periodicity_known"),
        ),
        sa.CheckConstraint(
            "(conflict_id IS NULL) = (conflict_reason IS NULL) "
            "AND char_length(conflict_reason) BETWEEN 3 AND 200",
            name=op.f("ck_expense_requests_conflict_whole"),
        ),
        sa.CheckConstraint(
            "amount_original > 0 AND amount_xaf > 0",
            name=op.f("ck_expense_requests_amounts_positive"),
        ),
        sa.CheckConstraint(
            "beneficiary_id IS NULL OR payee_id IS NULL",
            name=op.f("ck_expense_requests_one_beneficiary"),
        ),
        sa.CheckConstraint(
            "char_length(description) BETWEEN 3 AND 500",
            name=op.f("ck_expense_requests_description_length"),
        ),
        sa.CheckConstraint(
            "char_length(rationale) BETWEEN 3 AND 500",
            name=op.f("ck_expense_requests_rationale_length"),
        ),
        sa.CheckConstraint(
            "circuit_amount_xaf >= amount_xaf",
            name=op.f("ck_expense_requests_circuit_amount_covers"),
        ),
        sa.CheckConstraint(
            "phase_id IS NULL OR program_id IS NOT NULL",
            name=op.f("ck_expense_requests_phase_needs_program"),
        ),
        sa.CheckConstraint(
            "surplus_of_id <> id AND linked_to_id <> id",
            name=op.f("ck_expense_requests_not_itself"),
        ),
        sa.ForeignKeyConstraint(
            ["author_id"], ["jini.users.id"], name=op.f("fk_expense_requests_author_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["beneficiary_id"],
            ["jini.users.id"],
            name=op.f("fk_expense_requests_beneficiary_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["jini.expense_categories.id"],
            name=op.f("fk_expense_requests_category_id_expense_categories"),
        ),
        sa.ForeignKeyConstraint(
            ["conflict_id"], ["jini.users.id"], name=op.f("fk_expense_requests_conflict_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["jini.departments.id"],
            name=op.f("fk_expense_requests_department_id_departments"),
        ),
        sa.ForeignKeyConstraint(
            ["linked_to_id"],
            ["jini.expense_requests.id"],
            name=op.f("fk_expense_requests_linked_to_id_expense_requests"),
        ),
        sa.ForeignKeyConstraint(
            ["objective_id"],
            ["jini.objectives.id"],
            name=op.f("fk_expense_requests_objective_id_objectives"),
        ),
        sa.ForeignKeyConstraint(
            ["payee_id"],
            ["jini.external_payees.id"],
            name=op.f("fk_expense_requests_payee_id_external_payees"),
        ),
        sa.ForeignKeyConstraint(
            ["phase_id"],
            ["jini.program_phases.id"],
            name=op.f("fk_expense_requests_phase_id_program_phases"),
        ),
        sa.ForeignKeyConstraint(
            ["program_id"],
            ["jini.investment_programs.id"],
            name=op.f("fk_expense_requests_program_id_investment_programs"),
        ),
        sa.ForeignKeyConstraint(
            ["surplus_of_id"],
            ["jini.expense_requests.id"],
            name=op.f("fk_expense_requests_surplus_of_id_expense_requests"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_requests")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_expense_requests_author_id"),
        "expense_requests",
        ["author_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_expense_requests_beneficiary_id"),
        "expense_requests",
        ["beneficiary_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_expense_requests_department_id"),
        "expense_requests",
        ["department_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_expense_requests_linked_to_id"),
        "expense_requests",
        ["linked_to_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_expense_requests_payee_id"),
        "expense_requests",
        ["payee_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_expense_requests_surplus_of_id"),
        "expense_requests",
        ["surplus_of_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "external_payee_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("payee_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("method_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind <> 'archived' OR char_length(reason) >= 3",
            name=op.f("ck_external_payee_events_reason_required"),
        ),
        sa.CheckConstraint(
            "kind IN ('verified', 'archived')", name=op.f("ck_external_payee_events_kind_known")
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_external_payee_events_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["method_id"],
            ["jini.external_payee_methods.id"],
            name=op.f("fk_external_payee_events_method_id_external_payee_methods"),
        ),
        sa.ForeignKeyConstraint(
            ["payee_id"],
            ["jini.external_payees.id"],
            name=op.f("fk_external_payee_events_payee_id_external_payees"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_external_payee_events")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_external_payee_events_payee_id"),
        "external_payee_events",
        ["payee_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "expense_request_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("until", sa.Date(), nullable=True),
        sa.Column("spent_xaf", sa.Numeric(precision=20, scale=0), nullable=True),
        sa.Column("purchased_on", sa.Date(), nullable=True),
        sa.Column("commitment_id", sa.Uuid(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(kind = 'justified') = (spent_xaf IS NOT NULL AND purchased_on IS NOT NULL) "
            "AND spent_xaf >= 0",
            name=op.f("ck_expense_request_events_justified_whole"),
        ),
        sa.CheckConstraint(
            "actor_id IS NOT NULL OR kind = 'expired'",
            name=op.f("ck_expense_request_events_actor_required"),
        ),
        sa.CheckConstraint(
            "kind IN ('approved', 'rejected', 'cancelled', 'extended', 'expired', 'justified', "
            "'closed')",
            name=op.f("ck_expense_request_events_kind_known"),
        ),
        sa.CheckConstraint(
            "kind NOT IN ('rejected', 'cancelled', 'extended') OR char_length(reason) >= 3",
            name=op.f("ck_expense_request_events_reason_required"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_expense_request_events_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["commitment_id"],
            ["jini.commitments.id"],
            name=op.f("fk_expense_request_events_commitment_id_commitments"),
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["jini.expense_requests.id"],
            name=op.f("fk_expense_request_events_request_id_expense_requests"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_request_events")),
        sa.UniqueConstraint("seq", name=op.f("uq_expense_request_events_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_expense_request_events_request_id"),
        "expense_request_events",
        ["request_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "expense_request_files",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.CheckConstraint(
            "kind IN ('quote', 'receipt')", name=op.f("ck_expense_request_files_kind_known")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_expense_request_files_file_id_files")
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["jini.expense_requests.id"],
            name=op.f("fk_expense_request_files_request_id_expense_requests"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_request_files")),
        sa.UniqueConstraint(
            "request_id", "file_id", name=op.f("uq_expense_request_files_request_id")
        ),
        schema="jini",
    )
    op.create_table(
        "expense_request_installments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("amount_original", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column("amount_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.CheckConstraint(
            "amount_original > 0 AND amount_xaf > 0",
            name=op.f("ck_expense_request_installments_amounts_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["jini.expense_requests.id"],
            name=op.f("fk_expense_request_installments_request_id_expense_requests"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_request_installments")),
        sa.UniqueConstraint(
            "request_id", "position", name=op.f("uq_expense_request_installments_request_id")
        ),
        schema="jini",
    )
    op.create_table(
        "expense_request_reminders",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('expiring', 'advance_late')",
            name=op.f("ck_expense_request_reminders_kind_known"),
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["jini.expense_requests.id"],
            name=op.f("fk_expense_request_reminders_request_id_expense_requests"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_request_reminders")),
        sa.UniqueConstraint(
            "request_id", "kind", "due_on", name=op.f("uq_expense_request_reminders_request_id")
        ),
        schema="jini",
    )
    op.add_column(
        "expenses",
        sa.Column("over_budget", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        schema="jini",
    )
    for table, column, kind in (
        ("expense_corrections", "returned_on", sa.Date()),
        ("expense_corrections", "reference", sa.String(length=100)),
        ("expense_payments", "means", sa.String(length=16)),
        ("expenses", "request_id", sa.Uuid()),
        ("expenses", "beneficiary_id", sa.Uuid()),
        ("expenses", "conflict_id", sa.Uuid()),
        ("expenses", "purchase_on", sa.Date()),
    ):
        op.add_column(table, sa.Column(column, kind, nullable=True), schema="jini")
    op.create_index(
        op.f("ix_jini_expenses_request_id"), "expenses", ["request_id"], unique=False, schema="jini"
    )
    op.create_foreign_key(
        op.f("fk_expenses_beneficiary_id_users"),
        "expenses",
        "users",
        ["beneficiary_id"],
        ["id"],
        source_schema="jini",
        referent_schema="jini",
    )
    op.create_foreign_key(
        op.f("fk_expenses_conflict_id_users"),
        "expenses",
        "users",
        ["conflict_id"],
        ["id"],
        source_schema="jini",
        referent_schema="jini",
    )
    op.create_foreign_key(
        op.f("fk_expenses_request_id_expense_requests"),
        "expenses",
        "expense_requests",
        ["request_id"],
        ["id"],
        source_schema="jini",
        referent_schema="jini",
    )

    for table, name, condition in CHECKS:
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition, schema="jini")
    # Tables en ajout seul.
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE "
        "jini.external_payees, "
        "jini.external_payee_methods, "
        "jini.external_payee_events, "
        "jini.expense_requests, "
        "jini.expense_request_installments, "
        "jini.expense_request_files, "
        "jini.expense_request_events, "
        "jini.expense_request_reminders "
        "FROM jini_app"
    )


def downgrade() -> None:
    for table, name, _ in CHECKS:
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table, schema="jini", type_="check")
    # La clé étrangère et l'index partent avec leur colonne.
    for table, column in COLUMNS:
        op.drop_column(table, column, schema="jini")
    for table in reversed(TABLES):
        op.drop_table(table, schema="jini")
