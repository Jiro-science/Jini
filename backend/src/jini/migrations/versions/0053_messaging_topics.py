"""Messagerie, étape F5 (#222) : sujets avec titre dans un canal.

Le titre est chiffré comme le texte, dans une colonne à part, et suit les versions d'un message
corrigé. Le bandeau « Sujets en cours » et les lignes de rappel se calculent : aucune table.

Colonnes ajoutées, vides par défaut : la version précédente du code continue de marcher. Son
effacement, qui ne connaît que le texte, efface aussi le titre : c'est la base qui les lie.

Revision ID: 0053
Revises: 0052
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0053"
# Démo seulement : après la migration propre à la démo.
down_revision: str | None = "0052d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("messages", "message_versions")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("title", sa.LargeBinary()), schema="jini")
        op.create_check_constraint(
            op.f(f"ck_{table}_title_with_body"),
            table,
            "title IS NULL OR body IS NOT NULL",
            schema="jini",
        )
    op.create_check_constraint(
        op.f("ck_messages_title_on_topic"),
        "messages",
        "title IS NULL OR thread_id IS NULL",
        schema="jini",
    )
    op.execute(
        "CREATE FUNCTION jini.erase_title_with_body() RETURNS trigger LANGUAGE plpgsql "
        "SET search_path = '' AS $$ BEGIN NEW.title := NULL; RETURN NEW; END $$"
    )
    op.execute(
        "CREATE TRIGGER erase_title BEFORE UPDATE ON jini.messages FOR EACH ROW "
        "WHEN (NEW.body IS NULL) EXECUTE FUNCTION jini.erase_title_with_body()"
    )
    op.execute(
        "CREATE TRIGGER erase_title BEFORE UPDATE ON jini.message_versions FOR EACH ROW "
        "WHEN (NEW.body IS NULL) EXECUTE FUNCTION jini.erase_title_with_body()"
    )
    op.execute("GRANT UPDATE (title) ON TABLE jini.messages TO jini_app")


def downgrade() -> None:
    op.execute("DROP TRIGGER erase_title ON jini.messages")
    op.execute("DROP TRIGGER erase_title ON jini.message_versions")
    op.execute("DROP FUNCTION jini.erase_title_with_body()")
    op.drop_constraint(op.f("ck_messages_title_on_topic"), "messages", schema="jini")
    for table in reversed(TABLES):
        op.drop_constraint(op.f(f"ck_{table}_title_with_body"), table, schema="jini")
        op.drop_column(table, "title", schema="jini")
