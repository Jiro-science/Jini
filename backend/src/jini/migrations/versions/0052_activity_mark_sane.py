"""Messagerie : le repère « tout lu » reste une date plausible (audit du 23/12/2026, G1).

Une date de l'an 1 s'enregistrait mais ne se relisait plus. Le code la borne ; la base la refuse
aussi. Un repère impossible déjà enregistré est vidé : il ne servait plus.

La version précédente du code continue de marcher : elle n'écrit que des dates récentes, sauf à
appeler l'API à la main, ce qui est alors refusé.

Revision ID: 0052
Revises: 0051
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "ck_messaging_preferences_activity_read_sane"
SANE = "activity_read_at > '2020-01-01 00:00:00+00'"


def upgrade() -> None:
    op.execute(
        "UPDATE jini.messaging_preferences SET activity_read_at = NULL "
        "WHERE activity_read_at <= '2020-01-01 00:00:00+00'"
    )
    op.create_check_constraint(op.f(NAME), "messaging_preferences", SANE, schema="jini")


def downgrade() -> None:
    op.drop_constraint(op.f(NAME), "messaging_preferences", schema="jini", type_="check")
