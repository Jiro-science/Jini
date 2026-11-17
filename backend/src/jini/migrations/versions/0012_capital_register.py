"""Registre du capital : actionnaires, mouvements, justificatifs, événements (#84, SPEC §6.B).

Révision : 0012
Précédente : 0011

Quatre nouvelles tables en ajout seul (« rien ne s'efface », RG-03) : le rôle applicatif perd
UPDATE (il n'a déjà pas DELETE). Compatible avec le code précédent, qui les ignore.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _uuid_pk() -> sa.Column[object]:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "shareholders",
        _uuid_pk(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("registered_by", sa.Uuid(), nullable=False),
        sa.Column("registered_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('founder', 'external_shareholder')", name=op.f("ck_shareholders_kind_known")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_shareholders_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["registered_by"], ["jini.users.id"], name=op.f("fk_shareholders_registered_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shareholders")),
        sa.UniqueConstraint("user_id", name=op.f("uq_shareholders_user_id")),
        schema="jini",
    )
    op.create_table(
        "capital_movements",
        _uuid_pk(),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("shareholder_id", sa.Uuid(), nullable=False),
        sa.Column("from_shareholder_id", sa.Uuid(), nullable=True),
        sa.Column("subscription_id", sa.Uuid(), nullable=True),
        sa.Column("corrects_id", sa.Uuid(), nullable=True),
        sa.Column("shares", sa.BigInteger(), nullable=False),
        sa.Column("share_class", sa.String(length=32), nullable=True),
        sa.Column("unit_price", sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("amount_original", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column("amount_xaf", sa.Numeric(precision=20, scale=0), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("proposed_by", sa.Uuid(), nullable=False),
        sa.Column("proposed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "type IN ('subscription', 'capital_payment', 'share_transfer', "
            "'cash_contribution', 'in_kind_contribution', 'correction')",
            name=op.f("ck_capital_movements_type_known"),
        ),
        sa.CheckConstraint(
            "currency IN ('XAF', 'EUR')", name=op.f("ck_capital_movements_currency_known")
        ),
        sa.CheckConstraint(
            "amount_original >= 0 AND amount_xaf >= 0",
            name=op.f("ck_capital_movements_amounts_positive"),
        ),
        sa.CheckConstraint(
            "unit_price IS NULL OR unit_price >= 0",
            name=op.f("ck_capital_movements_unit_price_positive"),
        ),
        sa.CheckConstraint(
            "(type = 'correction') OR (type = 'capital_payment' AND shares = 0) "
            "OR (type NOT IN ('correction', 'capital_payment') AND shares > 0)",
            name=op.f("ck_capital_movements_shares_consistent"),
        ),
        sa.CheckConstraint(
            "(type = 'capital_payment') = (subscription_id IS NOT NULL)",
            name=op.f("ck_capital_movements_payment_has_subscription"),
        ),
        sa.CheckConstraint(
            "(type = 'share_transfer') = (from_shareholder_id IS NOT NULL)",
            name=op.f("ck_capital_movements_transfer_has_seller"),
        ),
        sa.CheckConstraint(
            "(type = 'correction') = (corrects_id IS NOT NULL)",
            name=op.f("ck_capital_movements_correction_has_target"),
        ),
        sa.CheckConstraint(
            "char_length(rationale) BETWEEN 3 AND 500",
            name=op.f("ck_capital_movements_rationale_length"),
        ),
        sa.ForeignKeyConstraint(
            ["shareholder_id"],
            ["jini.shareholders.id"],
            name=op.f("fk_capital_movements_shareholder_id_shareholders"),
        ),
        sa.ForeignKeyConstraint(
            ["from_shareholder_id"],
            ["jini.shareholders.id"],
            name=op.f("fk_capital_movements_from_shareholder_id_shareholders"),
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["jini.capital_movements.id"],
            name=op.f("fk_capital_movements_subscription_id_capital_movements"),
        ),
        sa.ForeignKeyConstraint(
            ["corrects_id"],
            ["jini.capital_movements.id"],
            name=op.f("fk_capital_movements_corrects_id_capital_movements"),
        ),
        sa.ForeignKeyConstraint(
            ["proposed_by"], ["jini.users.id"], name=op.f("fk_capital_movements_proposed_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_capital_movements")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_capital_movements_shareholder_id"),
        "capital_movements",
        ["shareholder_id"],
        schema="jini",
    )
    op.create_table(
        "capital_movement_files",
        _uuid_pk(),
        sa.Column("movement_id", sa.Uuid(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["movement_id"],
            ["jini.capital_movements.id"],
            name=op.f("fk_capital_movement_files_movement_id_capital_movements"),
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["jini.files.id"], name=op.f("fk_capital_movement_files_file_id_files")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_capital_movement_files")),
        sa.UniqueConstraint(
            "movement_id", "file_id", name=op.f("uq_capital_movement_files_movement_id")
        ),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_capital_movement_files_movement_id"),
        "capital_movement_files",
        ["movement_id"],
        schema="jini",
    )
    op.create_table(
        "capital_movement_events",
        _uuid_pk(),
        sa.Column("movement_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('validated', 'rejected', 'opposed', 'effective')",
            name=op.f("ck_capital_movement_events_kind_known"),
        ),
        sa.CheckConstraint(
            "kind NOT IN ('rejected', 'opposed') OR char_length(reason) >= 3",
            name=op.f("ck_capital_movement_events_reason_required"),
        ),
        sa.ForeignKeyConstraint(
            ["movement_id"],
            ["jini.capital_movements.id"],
            name=op.f("fk_capital_movement_events_movement_id_capital_movements"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["jini.users.id"], name=op.f("fk_capital_movement_events_actor_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_capital_movement_events")),
        schema="jini",
    )
    op.create_index(
        op.f("ix_jini_capital_movement_events_movement_id"),
        "capital_movement_events",
        ["movement_id"],
        schema="jini",
    )
    # Écrits en entier (pas de SQL formaté, Semgrep).
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.shareholders FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.capital_movements FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.capital_movement_files FROM jini_app")
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.capital_movement_events FROM jini_app"
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_jini_capital_movement_events_movement_id"),
        table_name="capital_movement_events",
        schema="jini",
    )
    op.drop_table("capital_movement_events", schema="jini")
    op.drop_index(
        op.f("ix_jini_capital_movement_files_movement_id"),
        table_name="capital_movement_files",
        schema="jini",
    )
    op.drop_table("capital_movement_files", schema="jini")
    op.drop_index(
        op.f("ix_jini_capital_movements_shareholder_id"),
        table_name="capital_movements",
        schema="jini",
    )
    op.drop_table("capital_movements", schema="jini")
    op.drop_table("shareholders", schema="jini")
