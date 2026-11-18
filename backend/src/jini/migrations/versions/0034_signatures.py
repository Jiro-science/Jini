"""Signature électronique (SPEC §6.H, lot 6) : demandes, signataires, événements, codes, résultats.

Révision : 0034
Précédente : 0033

Huit nouvelles tables en ajout seul, dont les champs à remplir et leurs valeurs.
Compatible avec le code précédent (que des ajouts).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "signature_requests",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("document_sha256", sa.LargeBinary(length=32), nullable=False),
        sa.Column("sequential", sa.Boolean(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verification_code", sa.String(length=19), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(title) BETWEEN 2 AND 160", name=op.f("ck_signature_requests_title_length")
        ),
        sa.CheckConstraint(
            "octet_length(document_sha256) = 32", name=op.f("ck_signature_requests_digest_length")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_signature_requests_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_signature_requests_file_id_files")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signature_requests")),
        sa.UniqueConstraint(
            "verification_code", name=op.f("uq_signature_requests_verification_code")
        ),
        schema="jini",
    )
    op.create_table(
        "signature_results",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("certificate_file_id", sa.Uuid(), nullable=False),
        sa.Column("sha256", sa.LargeBinary(length=32), nullable=False),
        sa.Column("sealed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["certificate_file_id"],
            ["jini.files.id"],
            name=op.f("fk_signature_results_certificate_file_id_files"),
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_signature_results_file_id_files")
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["jini.signature_requests.id"],
            name=op.f("fk_signature_results_request_id_signature_requests"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signature_results")),
        sa.UniqueConstraint("request_id", name=op.f("uq_signature_results_request_id")),
        schema="jini",
    )
    op.create_table(
        "signature_signers",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(length=32), nullable=True),
        sa.CheckConstraint(
            "(email IS NULL) = (token_hash IS NULL)",
            name=op.f("ck_signature_signers_external_has_link"),
        ),
        sa.CheckConstraint(
            "(user_id IS NULL) <> (email IS NULL)",
            name=op.f("ck_signature_signers_account_or_email"),
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["jini.signature_requests.id"],
            name=op.f("fk_signature_signers_request_id_signature_requests"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_signature_signers_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signature_signers")),
        sa.UniqueConstraint("request_id", "position", name=op.f("uq_signature_signers_request_id")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_signature_signers_token_hash")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_signature_signers_request_id"),
        "signature_signers",
        ["request_id"],
        unique=False,
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_signature_signers_user_id"),
        "signature_signers",
        ["user_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "signature_codes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("signer_id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["signer_id"],
            ["jini.signature_signers.id"],
            name=op.f("fk_signature_codes_signer_id_signature_signers"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signature_codes")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_signature_codes_signer_id"),
        "signature_codes",
        ["signer_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "signature_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("signer_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("consent_sha256", sa.LargeBinary(length=32), nullable=True),
        sa.Column("document_sha256", sa.LargeBinary(length=32), nullable=True),
        sa.Column("method", sa.String(length=32), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind <> 'signed' OR (consent_sha256 IS NOT NULL AND document_sha256 IS NOT NULL)",
            name=op.f("ck_signature_events_signature_proof"),
        ),
        sa.CheckConstraint(
            "kind IN ('sent', 'viewed', 'code_sent', 'signed', 'declined', 'cancelled', "
            "'completed', 'sealed')",
            name=op.f("ck_signature_events_kind_known"),
        ),
        sa.CheckConstraint(
            "kind NOT IN ('declined', 'cancelled') OR char_length(reason) >= 3",
            name=op.f("ck_signature_events_reason_required"),
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["jini.signature_requests.id"],
            name=op.f("fk_signature_events_request_id_signature_requests"),
        ),
        sa.ForeignKeyConstraint(
            ["signer_id"],
            ["jini.signature_signers.id"],
            name=op.f("fk_signature_events_signer_id_signature_signers"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signature_events")),
        sa.UniqueConstraint("seq", name=op.f("uq_signature_events_seq")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_signature_events_request_id"),
        "signature_events",
        ["request_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "signature_code_attempts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code_id", sa.Uuid(), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["code_id"],
            ["jini.signature_codes.id"],
            name=op.f("fk_signature_code_attempts_code_id_signature_codes"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signature_code_attempts")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_signature_code_attempts_code_id"),
        "signature_code_attempts",
        ["code_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "signature_fields",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("signer_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("expected", sa.String(length=120), nullable=True),
        sa.CheckConstraint(
            "kind IN ('text', 'date', 'checkbox', 'mention')",
            name=op.f("ck_signature_fields_kind_known"),
        ),
        sa.CheckConstraint(
            "char_length(label) BETWEEN 2 AND 80", name=op.f("ck_signature_fields_label_length")
        ),
        sa.CheckConstraint(
            "kind <> 'mention' OR expected IS NOT NULL",
            name=op.f("ck_signature_fields_mention_text"),
        ),
        sa.ForeignKeyConstraint(
            ["signer_id"],
            ["jini.signature_signers.id"],
            name=op.f("fk_signature_fields_signer_id_signature_signers"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signature_fields")),
        sa.UniqueConstraint("signer_id", "position", name=op.f("uq_signature_fields_signer_id")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_signature_fields_signer_id"),
        "signature_fields",
        ["signer_id"],
        unique=False,
        schema="jini",
    )
    op.create_table(
        "signature_field_values",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("field_id", sa.Uuid(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("filled_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(value) <= 200", name=op.f("ck_signature_field_values_value_length")
        ),
        sa.ForeignKeyConstraint(
            ["field_id"],
            ["jini.signature_fields.id"],
            name=op.f("fk_signature_field_values_field_id_signature_fields"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signature_field_values")),
        sa.UniqueConstraint("field_id", name=op.f("uq_signature_field_values_field_id")),
        schema="jini",
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signature_fields FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signature_field_values FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signature_requests FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signature_results FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signature_signers FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signature_codes FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signature_events FROM jini_app")
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signature_code_attempts FROM jini_app"
    )


def downgrade() -> None:
    op.drop_table("signature_field_values", schema="jini")
    op.drop_table("signature_fields", schema="jini")
    op.drop_table("signature_code_attempts", schema="jini")
    op.drop_table("signature_events", schema="jini")
    op.drop_table("signature_codes", schema="jini")
    op.drop_table("signature_signers", schema="jini")
    op.drop_table("signature_results", schema="jini")
    op.drop_table("signature_requests", schema="jini")
