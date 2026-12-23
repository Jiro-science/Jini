"""Équipes automatiques (ADR-0056, #231).

Une équipe commune peut suivre une règle : `rule` et, pour les pôles, `rule_departments`. Vide,
elle reste manuelle : aucune équipe existante ne change. `by_rule` marque une entrée due à la règle.
`message_team_exclusions` garde les personnes exclues par la direction (des UUID ; le « pourquoi »
est au journal d'audit).

L'ancien code ignore ces colonnes : relancé, il garde les membres inscrits sans plus rien mettre à
jour, et ne connaît pas les exclusions. Au retour arrière, une équipe automatique devient manuelle
avec ses membres du moment ; les exclusions restent au journal d'audit.

Revision ID: 0057
Revises: 0056
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0057"
down_revision: str | None = "0056"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TEAMS, MEMBERS, EXCLUSIONS = "message_teams", "message_team_members", "message_team_exclusions"
CHECKS = {
    "rule_known": "rule IN ('everyone', 'employees', 'shareholders', 'departments')",
    "rule_when_shared": "rule IS NULL OR kind = 'shared'",
    "departments_of_the_rule": (
        "(rule IS NOT DISTINCT FROM 'departments') = (cardinality(rule_departments) > 0)"
    ),
}


def _person(name: str, *, nullable: bool = False) -> sa.Column[object]:
    return sa.Column(
        name,
        sa.Uuid(),
        sa.ForeignKey("jini.users.id", name=op.f(f"fk_{EXCLUSIONS}_{name}_users")),
        nullable=nullable,
    )


def upgrade() -> None:
    op.add_column(TEAMS, sa.Column("rule", sa.String(16)), schema="jini")
    op.add_column(
        TEAMS,
        sa.Column(
            "rule_departments", sa.ARRAY(sa.Uuid()), server_default=sa.text("'{}'"), nullable=False
        ),
        schema="jini",
    )
    for name, condition in CHECKS.items():
        op.create_check_constraint(op.f(f"ck_{TEAMS}_{name}"), TEAMS, condition, schema="jini")
    op.add_column(
        MEMBERS,
        sa.Column("by_rule", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        schema="jini",
    )
    op.create_table(
        EXCLUSIONS,
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "team_id",
            sa.Uuid(),
            sa.ForeignKey(f"jini.{TEAMS}.id", name=op.f(f"fk_{EXCLUSIONS}_team_id_{TEAMS}")),
            nullable=False,
        ),
        _person("user_id"),
        _person("excluded_by"),
        sa.Column("excluded_at", sa.DateTime(timezone=True), nullable=False),
        _person("readmitted_by", nullable=True),
        sa.Column("readmitted_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{EXCLUSIONS}")),
        sa.CheckConstraint(
            "(readmitted_at IS NULL) = (readmitted_by IS NULL)",
            name=op.f(f"ck_{EXCLUSIONS}_readmission_whole"),
        ),
        schema="jini",
    )
    op.create_index(
        f"uq_{EXCLUSIONS}_current",
        EXCLUSIONS,
        ["team_id", "user_id"],
        unique=True,
        schema="jini",
        postgresql_where=sa.text("readmitted_at IS NULL"),
    )
    op.execute("GRANT UPDATE (rule, rule_departments) ON TABLE jini.message_teams TO jini_app")
    op.execute("GRANT UPDATE (by_rule) ON TABLE jini.message_team_members TO jini_app")
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE jini.message_team_exclusions FROM jini_app"
    )
    op.execute(
        "GRANT UPDATE (readmitted_by, readmitted_at) "
        "ON TABLE jini.message_team_exclusions TO jini_app"
    )


def downgrade() -> None:
    op.drop_table(EXCLUSIONS, schema="jini")
    op.drop_column(MEMBERS, "by_rule", schema="jini")
    for name in CHECKS:
        op.drop_constraint(op.f(f"ck_{TEAMS}_{name}"), TEAMS, schema="jini", type_="check")
    op.drop_column(TEAMS, "rule_departments", schema="jini")
    op.drop_column(TEAMS, "rule", schema="jini")
