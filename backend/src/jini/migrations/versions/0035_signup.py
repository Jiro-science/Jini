"""Inscription par lien (SPEC §3.4, #19) : liens à durée limitée et comptes en attente.

Révision : 0035
Précédente : 0034

- `signup_links` et `signup_uses` (ajout seul) : un lien ne sert qu'une fois ;
- `users.status` admet `pending` : un compte créé par un lien n'a ni droit ni accès avant
  qu'une décision du registre lui donne une qualité ou une fonction.
Retour arrière : un compte encore en attente passe en `disabled` (le code précédent ne connaît
pas l'état ; il resterait sans accès).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUS = "ck_users_status_known"


def _status(condition: str) -> None:
    op.drop_constraint(op.f(STATUS), "users", schema="jini", type_="check")
    op.create_check_constraint(op.f(STATUS), "users", condition, schema="jini")


def upgrade() -> None:
    _status("status IN ('active', 'disabled', 'pending')")
    op.create_table(
        "signup_links",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("purpose", sa.String(length=16), nullable=False),
        sa.Column("note", sa.String(length=160), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "purpose IN ('shareholder', 'employee')", name=op.f("ck_signup_links_purpose_known")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["jini.users.id"], name=op.f("fk_signup_links_created_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signup_links")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_signup_links_token_hash")),
        schema="jini",
    )
    op.create_table(
        "signup_uses",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("link_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["link_id"], ["jini.signup_links.id"], name=op.f("fk_signup_uses_link_id_signup_links")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["jini.users.id"], name=op.f("fk_signup_uses_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signup_uses")),
        sa.UniqueConstraint("link_id", name=op.f("uq_signup_uses_link_id")),
        sa.UniqueConstraint("user_id", name=op.f("uq_signup_uses_user_id")),
        schema="jini",
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signup_links FROM jini_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.signup_uses FROM jini_app")


def downgrade() -> None:
    op.drop_table("signup_uses", schema="jini")
    op.drop_table("signup_links", schema="jini")
    op.execute("UPDATE jini.users SET status = 'disabled' WHERE status = 'pending'")
    _status("status IN ('active', 'disabled')")
