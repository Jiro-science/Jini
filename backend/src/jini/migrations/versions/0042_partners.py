"""Partenaires (SPEC §6.I, #167).

Révision : 0042
Précédente : 0041

Cinq nouvelles tables en ajout seul : fiches, pôles concernés, historique des statuts,
commentaires et lien avec les demandes de signature. Compatible avec le code précédent (que des
ajouts) ; le retour arrière supprime ces tables seulement.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "partners",
    "partner_departments",
    "partner_status_changes",
    "partner_comments",
    "partner_signatures",
)


def upgrade() -> None:
    op.create_table(
        "partners",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("contact", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("referent_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 2 AND 160", name=op.f("ck_partners_name_length")
        ),
        sa.CheckConstraint(
            "char_length(reason) BETWEEN 3 AND 2000", name=op.f("ck_partners_reason_length")
        ),
        sa.CheckConstraint(
            "contact IS NULL OR char_length(contact) <= 300", name=op.f("ck_partners_contact_short")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_partners_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["referent_id"], ["jini.users.id"], name=op.f("fk_partners_referent_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_partners")),
        schema="jini",
    )
    op.create_table(
        "partner_comments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("partner_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(body) BETWEEN 1 AND 2000", name=op.f("ck_partner_comments_body_length")
        ),
        sa.ForeignKeyConstraint(
            ["author_id"], ["jini.users.id"], name=op.f("fk_partner_comments_author_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["partner_id"],
            ["jini.partners.id"],
            name=op.f("fk_partner_comments_partner_id_partners"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_partner_comments")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_partner_comments_partner_id"),
        "partner_comments",
        ["partner_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "partner_departments",
        sa.Column("partner_id", sa.Uuid(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["jini.departments.id"],
            name=op.f("fk_partner_departments_department_id_departments"),
        ),
        sa.ForeignKeyConstraint(
            ["partner_id"],
            ["jini.partners.id"],
            name=op.f("fk_partner_departments_partner_id_partners"),
        ),
        sa.PrimaryKeyConstraint("partner_id", "department_id", name=op.f("pk_partner_departments")),
        schema="jini",
    )
    op.create_table(
        "partner_signatures",
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("partner_id", sa.Uuid(), nullable=False),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["partner_id"],
            ["jini.partners.id"],
            name=op.f("fk_partner_signatures_partner_id_partners"),
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["jini.signature_requests.id"],
            name=op.f("fk_partner_signatures_request_id_signature_requests"),
        ),
        sa.PrimaryKeyConstraint("request_id", name=op.f("pk_partner_signatures")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_partner_signatures_partner_id"),
        "partner_signatures",
        ["partner_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "partner_status_changes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("partner_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("request_id", sa.Uuid(), nullable=True),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(status = 'signed') = (request_id IS NOT NULL)",
            name=op.f("ck_partner_status_changes_signed_by_signature"),
        ),
        sa.CheckConstraint(
            "status IN ('targeted', 'in_discussion', 'to_sign', 'signed', 'ended')",
            name=op.f("ck_partner_status_changes_status_known"),
        ),
        sa.CheckConstraint(
            "char_length(reason) BETWEEN 3 AND 1000",
            name=op.f("ck_partner_status_changes_reason_length"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_partner_status_changes_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["partner_id"],
            ["jini.partners.id"],
            name=op.f("fk_partner_status_changes_partner_id_partners"),
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["jini.signature_requests.id"],
            name=op.f("fk_partner_status_changes_request_id_signature_requests"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_partner_status_changes")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_partner_status_changes_partner_id"),
        "partner_status_changes",
        ["partner_id"],
        unique=False,
        schema="jini",
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.partners FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.partner_departments FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.partner_status_changes FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.partner_comments FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.partner_signatures FROM jini_app")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table, schema="jini")
