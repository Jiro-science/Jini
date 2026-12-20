"""Modèles de documents et paie (SPEC §6.H, §6.J, ADR-0048).

Révision : 0040
Précédente : 0039

Six nouvelles tables en ajout seul. Compatible avec le code précédent (que des ajouts).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "employment_contracts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("job_title", sa.String(length=120), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("contract_type", sa.String(length=16), nullable=False),
        sa.Column("hired_on", sa.Date(), nullable=False),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column("base_salary_xaf", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "contract_type IN ('permanent', 'fixed_term', 'internship', 'other')",
            name=op.f("ck_employment_contracts_type_known"),
        ),
        sa.CheckConstraint(
            "base_salary_xaf >= 0", name=op.f("ck_employment_contracts_salary_positive")
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_employment_contracts_rationale_required")
        ),
        sa.CheckConstraint(
            "ended_on IS NULL OR ended_on >= hired_on",
            name=op.f("ck_employment_contracts_dates_ordered"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_employment_contracts_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["jini.departments.id"],
            name=op.f("fk_employment_contracts_department_id_departments"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_employment_contracts_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_employment_contracts")),
        sa.UniqueConstraint("seq", name=op.f("uq_employment_contracts_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_employment_contracts_user_id"),
        "employment_contracts",
        ["user_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "payroll_items",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("period", sa.Date(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('bonus', 'overtime', 'absence', 'leave', 'advance')",
            name=op.f("ck_payroll_items_kind_known"),
        ),
        sa.CheckConstraint(
            "EXTRACT(day FROM period) = 1", name=op.f("ck_payroll_items_first_of_month")
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_payroll_items_rationale_required")
        ),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_payroll_items_quantity_positive")),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_payroll_items_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_payroll_items_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payroll_items")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_payroll_items_period"),
        "payroll_items",
        ["period"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_payroll_items_user_id"),
        "payroll_items",
        ["user_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "generated_documents",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("template_code", sa.String(length=40), nullable=False),
        sa.Column("template_version", sa.Integer(), nullable=False),
        sa.Column("provisional", sa.Boolean(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_generated_documents_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_generated_documents_file_id_files")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_generated_documents")),
        sa.UniqueConstraint("file_id", name=op.f("uq_generated_documents_file_id")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_generated_documents_created_by"),
        "generated_documents",
        ["created_by"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "payroll_item_cancellations",
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("cancelled_by", sa.Uuid(), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(rationale) >= 3",
            name=op.f("ck_payroll_item_cancellations_rationale_required"),
        ),
        sa.ForeignKeyConstraint(
            ["cancelled_by"],
            ["jini.users.id"],
            name=op.f("fk_payroll_item_cancellations_cancelled_by_users"),
        ),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["jini.payroll_items.id"],
            name=op.f("fk_payroll_item_cancellations_item_id_payroll_items"),
        ),
        sa.PrimaryKeyConstraint("item_id", name=op.f("pk_payroll_item_cancellations")),
        schema="jini",
    )
    op.create_table(
        "payslips",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("period", sa.Date(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("template_version", sa.Integer(), nullable=True),
        sa.Column("rectifies_id", sa.Uuid(), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("gross_xaf", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("deductions_xaf", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("net_xaf", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "source IN ('uploaded', 'generated')", name=op.f("ck_payslips_source_known")
        ),
        sa.CheckConstraint(
            "(rectifies_id IS NULL) = (rationale IS NULL)",
            name=op.f("ck_payslips_rectification_explained"),
        ),
        sa.CheckConstraint("EXTRACT(day FROM period) = 1", name=op.f("ck_payslips_first_of_month")),
        sa.CheckConstraint(
            "num_nulls(gross_xaf, deductions_xaf, net_xaf) IN (0, 3)",
            name=op.f("ck_payslips_amounts_together"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_payslips_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_payslips_file_id_files")
        ),
        sa.ForeignKeyConstraint(
            ["rectifies_id"], ["jini.payslips.id"], name=op.f("fk_payslips_rectifies_id_payslips")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_payslips_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payslips")),
        sa.UniqueConstraint("file_id", name=op.f("uq_payslips_file_id")),
        sa.UniqueConstraint("rectifies_id", name=op.f("uq_payslips_rectifies_id")),
        sa.UniqueConstraint("seq", name=op.f("uq_payslips_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_payslips_period"), "payslips", ["period"], unique=False, schema="jini"
    )
    op.create_index(
        op.f("ix_jini_payslips_user_id"), "payslips", ["user_id"], unique=False, schema="jini"
    )
    op.create_table(
        "template_versions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("payslip", sa.Boolean(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('provisional', 'validated')", name=op.f("ck_template_versions_status_known")
        ),
        sa.CheckConstraint(
            "char_length(rationale) >= 3", name=op.f("ck_template_versions_rationale_required")
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_template_versions_version_positive")),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_template_versions_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_template_versions_file_id_files")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_template_versions")),
        sa.UniqueConstraint("seq", name=op.f("uq_template_versions_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_template_versions_code"),
        "template_versions",
        ["code"],
        unique=False,
        schema="jini",
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.employment_contracts FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.payroll_items FROM jini_app")
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.payroll_item_cancellations FROM jini_app"
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.payslips FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.template_versions FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.generated_documents FROM jini_app")


def downgrade() -> None:
    op.drop_table("generated_documents", schema="jini")
    op.drop_table("template_versions", schema="jini")
    op.drop_table("payslips", schema="jini")
    op.drop_table("payroll_item_cancellations", schema="jini")
    op.drop_table("payroll_items", schema="jini")
    op.drop_table("employment_contracts", schema="jini")
