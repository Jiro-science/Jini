"""Messagerie, étape F2 (#209) : équipes ouvertes à tous, canaux privés, réglages.

- équipe commune : propriétaires, couleur, logo, réglages, fermeture. Le créateur d'une équipe
  existante en devient propriétaire, s'il en est encore membre ;
- canal privé : un **genre à part** (`private`) avec ses participants. La version précédente du
  code le traite comme un groupe, lu de ses seuls participants : elle ne l'ouvre jamais à l'équipe ;
- `notify` remplace la sourdine (`muted`, toujours écrite pour la version précédente) ; `hidden` :
  canal masqué pour soi ;
- `everyone` distingue une mention de tous d'une mention en personne.

Colonnes ajoutées et contraintes assouplies : la version précédente du code continue de marcher.

Revision ID: 0050
Revises: 0049
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TEAMS, MEMBERS, TALKS = "message_teams", "message_team_members", "conversations"
PEOPLE, STATES = "conversation_participants", "conversation_states"


def _check(table: str, name: str, rule: str) -> None:
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule, schema="jini")


def _drop_check(table: str, name: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, schema="jini", type_="check")


def _flag(name: str, default: str) -> sa.Column[bool]:
    return sa.Column(name, sa.Boolean(), server_default=sa.text(default), nullable=False)


def _closing(table: str) -> None:
    op.add_column(table, sa.Column("closed_at", sa.DateTime(timezone=True)), schema="jini")
    op.add_column(table, sa.Column("closed_by", sa.Uuid()), schema="jini")
    op.create_foreign_key(
        op.f(f"fk_{table}_closed_by_users"),
        table,
        "users",
        ["closed_by"],
        ["id"],
        source_schema="jini",
        referent_schema="jini",
    )


def upgrade() -> None:
    op.add_column(TEAMS, sa.Column("color", sa.String(10)), schema="jini")
    op.add_column(TEAMS, sa.Column("logo_file_id", sa.Uuid()), schema="jini")
    op.create_foreign_key(
        op.f("fk_message_teams_logo_file_id_files"),
        TEAMS,
        "files",
        ["logo_file_id"],
        ["id"],
        source_schema="jini",
        referent_schema="jini",
    )
    op.add_column(TEAMS, _flag("members_create", "true"), schema="jini")
    op.add_column(TEAMS, _flag("members_call", "true"), schema="jini")
    _closing(TEAMS)
    _check(TEAMS, "color_known", "color IN ('green', 'amber', 'blue', 'purple', 'navy')")
    _check(
        TEAMS,
        "managed_when_shared",
        "kind = 'shared' OR (logo_file_id IS NULL AND closed_at IS NULL)",
    )
    op.add_column(MEMBERS, _flag("owner", "false"), schema="jini")
    op.execute(
        "UPDATE jini.message_team_members m SET owner = true FROM jini.message_teams t "
        "WHERE t.id = m.team_id AND t.created_by = m.user_id AND m.removed_at IS NULL"
    )

    _drop_check(TALKS, "kind_known")
    _check(TALKS, "kind_known", "kind IN ('direct', 'group', 'channel', 'private')")
    _drop_check(TALKS, "team_of_a_channel")
    _check(TALKS, "team_of_a_channel", "(kind IN ('channel', 'private')) = (team_id IS NOT NULL)")
    _drop_check(TALKS, "name_by_kind")
    _check(
        TALKS,
        "name_by_kind",
        "CASE WHEN kind = 'direct' THEN name IS NULL "
        "WHEN kind IN ('channel', 'private') THEN name IS NOT NULL ELSE true END",
    )
    _closing(TALKS)
    _check(TALKS, "general_is_open", "NOT general OR (kind = 'channel' AND closed_at IS NULL)")
    _check(TALKS, "only_a_channel_closes", "closed_at IS NULL OR kind IN ('channel', 'private')")
    op.add_column(PEOPLE, _flag("owner", "false"), schema="jini")

    op.add_column(STATES, sa.Column("notify", sa.String(10)), schema="jini")
    op.add_column(STATES, _flag("hidden", "false"), schema="jini")
    _check(STATES, "notify_known", "notify IN ('all', 'mentions', 'none')")
    op.execute("UPDATE jini.conversation_states SET notify = 'none' WHERE muted")
    op.add_column("message_mentions", _flag("everyone", "false"), schema="jini")

    op.execute(
        "GRANT UPDATE (name, color, logo_file_id, members_create, members_call, closed_at, "
        "closed_by) ON TABLE jini.message_teams TO jini_app"
    )
    op.execute("GRANT UPDATE (owner) ON TABLE jini.message_team_members TO jini_app")
    op.execute("GRANT UPDATE (closed_at, closed_by) ON TABLE jini.conversations TO jini_app")
    op.execute("GRANT UPDATE (owner) ON TABLE jini.conversation_participants TO jini_app")
    op.execute("GRANT UPDATE (everyone) ON TABLE jini.message_mentions TO jini_app")


def downgrade() -> None:
    # Sans le genre « private », un canal privé devient un groupe : ses seuls membres le lisent.
    op.execute("REVOKE UPDATE (everyone) ON TABLE jini.message_mentions FROM jini_app")
    op.execute("REVOKE UPDATE (owner) ON TABLE jini.conversation_participants FROM jini_app")
    op.execute("REVOKE UPDATE (closed_at, closed_by) ON TABLE jini.conversations FROM jini_app")
    op.execute("REVOKE UPDATE (owner) ON TABLE jini.message_team_members FROM jini_app")
    op.execute(
        "REVOKE UPDATE (name, color, logo_file_id, members_create, members_call, closed_at, "
        "closed_by) ON TABLE jini.message_teams FROM jini_app"
    )
    op.drop_column("message_mentions", "everyone", schema="jini")
    _drop_check(STATES, "notify_known")
    op.drop_column(STATES, "hidden", schema="jini")
    op.drop_column(STATES, "notify", schema="jini")
    op.drop_column(PEOPLE, "owner", schema="jini")
    for name in ("only_a_channel_closes", "general_is_open", "name_by_kind", "team_of_a_channel"):
        _drop_check(TALKS, name)
    _drop_check(TALKS, "kind_known")
    op.drop_constraint(
        op.f("fk_conversations_closed_by_users"), TALKS, schema="jini", type_="foreignkey"
    )
    op.drop_column(TALKS, "closed_by", schema="jini")
    op.drop_column(TALKS, "closed_at", schema="jini")
    op.execute(
        "UPDATE jini.conversations SET kind = 'group', team_id = NULL WHERE kind = 'private'"
    )
    _check(TALKS, "kind_known", "kind IN ('direct', 'group', 'channel')")
    _check(TALKS, "team_of_a_channel", "(kind = 'channel') = (team_id IS NOT NULL)")
    _check(
        TALKS,
        "name_by_kind",
        "CASE kind WHEN 'direct' THEN name IS NULL WHEN 'channel' THEN name IS NOT NULL "
        "ELSE true END",
    )
    op.drop_column(MEMBERS, "owner", schema="jini")
    _drop_check(TEAMS, "managed_when_shared")
    _drop_check(TEAMS, "color_known")
    for name in ("closed_by_users", "logo_file_id_files"):
        op.drop_constraint(
            op.f(f"fk_message_teams_{name}"), TEAMS, schema="jini", type_="foreignkey"
        )
    for column in (
        "closed_by",
        "closed_at",
        "members_call",
        "members_create",
        "logo_file_id",
        "color",
    ):
        op.drop_column(TEAMS, column, schema="jini")
