"""Messagerie, étape F0 (#207) : groupe sans nom, et historique d'une conversation à deux
partagé dans un groupe.

- le nom d'un groupe devient facultatif ;
- `shared_from`, `shared_until` : conversation à deux dont le groupe lit l'historique, et dernier
  message partagé. Un lien borné, jamais une copie ; écrit à la création, jamais modifié (le rôle
  applicatif n'a UPDATE que sur `name`).

Colonnes ajoutées et contrainte assouplie : la version précédente du code continue de marcher.

Revision ID: 0049
Revises: 0048
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "conversations"
OLD = "ck_conversations_name_unless_direct"
NEW = "ck_conversations_name_by_kind"
SHARE = "ck_conversations_share_in_a_group"
SOURCE = "fk_conversations_shared_from_conversations"


def upgrade() -> None:
    op.drop_constraint(op.f(OLD), TABLE, schema="jini", type_="check")
    op.create_check_constraint(
        op.f(NEW),
        TABLE,
        "CASE kind WHEN 'direct' THEN name IS NULL WHEN 'channel' THEN name IS NOT NULL "
        "ELSE true END",
        schema="jini",
    )
    op.add_column(TABLE, sa.Column("shared_from", sa.Uuid()), schema="jini")
    op.add_column(TABLE, sa.Column("shared_until", sa.BigInteger()), schema="jini")
    op.create_foreign_key(
        op.f(SOURCE),
        TABLE,
        TABLE,
        ["shared_from"],
        ["id"],
        source_schema="jini",
        referent_schema="jini",
    )
    op.create_index(
        op.f("ix_jini_conversations_shared_from"), TABLE, ["shared_from"], schema="jini"
    )
    op.create_check_constraint(
        op.f(SHARE),
        TABLE,
        "(shared_from IS NULL) = (shared_until IS NULL) "
        "AND (shared_from IS NULL OR kind = 'group')",
        schema="jini",
    )


def downgrade() -> None:
    op.drop_constraint(op.f(SHARE), TABLE, schema="jini", type_="check")
    op.drop_index(op.f("ix_jini_conversations_shared_from"), TABLE, schema="jini")
    op.drop_constraint(op.f(SOURCE), TABLE, schema="jini", type_="foreignkey")
    op.drop_column(TABLE, "shared_until", schema="jini")
    op.drop_column(TABLE, "shared_from", schema="jini")
    op.drop_constraint(op.f(NEW), TABLE, schema="jini", type_="check")
    # La version précédente exige un nom.
    op.execute(
        "UPDATE jini.conversations SET name = 'Groupe' WHERE kind = 'group' AND name IS NULL"
    )
    op.create_check_constraint(
        op.f(OLD), TABLE, "(kind = 'direct') = (name IS NULL)", schema="jini"
    )
