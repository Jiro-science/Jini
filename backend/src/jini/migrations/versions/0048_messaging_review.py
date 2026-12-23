"""Messagerie : corrections de l'audit et décisions du porteur (22/12/2026, ADR-0053).

- appareils : session qui les a enregistrés, type (« web », « expo » réservé au mobile), et clés
  facultatives hors du Web Push ; la purge efface un appareil coupé ;
- passage dans un groupe : dernier message à l'arrivée et au départ, nom d'alors, pour les 30
  jours de relecture ;
- signalement clos : motif et suite effacés après un an.

Colonnes ajoutées et contraintes assouplies : la version précédente du code continue de marcher.

Revision ID: 0048
Revises: 0047
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0048"
down_revision: str | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CLOSED = "ck_message_reports_closed_with_outcome"


def upgrade() -> None:
    devices = "push_subscriptions"
    op.add_column(devices, sa.Column("session_id", sa.Uuid()), schema="jini")
    op.add_column(
        devices,
        sa.Column("kind", sa.String(10), server_default=sa.text("'web'"), nullable=False),
        schema="jini",
    )
    op.alter_column(devices, "public_key", nullable=True, schema="jini")
    op.alter_column(devices, "auth_secret", nullable=True, schema="jini")
    op.create_check_constraint(
        op.f("ck_push_subscriptions_kind_known"), devices, "kind IN ('web', 'expo')", schema="jini"
    )
    op.create_check_constraint(
        op.f("ck_push_subscriptions_web_has_keys"),
        devices,
        "kind <> 'web' OR (public_key IS NOT NULL AND auth_secret IS NOT NULL)",
        schema="jini",
    )
    # La purge ne lit ni l'adresse ni les clés d'un appareil.
    op.execute(
        "GRANT SELECT (id, active, updated_at), DELETE ON TABLE jini.push_subscriptions "
        "TO jini_purge"
    )

    people = "conversation_participants"
    op.add_column(people, sa.Column("joined_seq", sa.BigInteger()), schema="jini")
    op.add_column(people, sa.Column("left_seq", sa.BigInteger()), schema="jini")
    op.add_column(people, sa.Column("left_name", sa.String(80)), schema="jini")
    op.execute(
        "GRANT UPDATE (left_seq, left_name) ON TABLE jini.conversation_participants TO jini_app"
    )

    reports = "message_reports"
    op.add_column(reports, sa.Column("erased_at", sa.DateTime(timezone=True)), schema="jini")
    op.alter_column(reports, "reason", nullable=True, schema="jini")
    op.drop_constraint(op.f(CLOSED), reports, schema="jini", type_="check")
    # Textes déjà effacés, vidés par un retour arrière : ils restent effacés.
    op.execute(
        "UPDATE jini.message_reports SET erased_at = closed_at, reason = NULL, outcome = NULL "
        "WHERE closed_at IS NOT NULL AND octet_length(reason) = 0"
    )
    op.create_check_constraint(
        op.f(CLOSED),
        reports,
        "CASE WHEN erased_at IS NULL "
        "THEN reason IS NOT NULL AND (closed_at IS NULL) = (outcome IS NULL) "
        "ELSE closed_at IS NOT NULL AND reason IS NULL AND outcome IS NULL END",
        schema="jini",
    )
    op.execute(
        "GRANT UPDATE (reason, outcome, erased_at) ON TABLE jini.message_reports TO jini_purge"
    )


def downgrade() -> None:
    reports = "message_reports"
    op.execute(
        "REVOKE UPDATE (reason, outcome, erased_at) ON TABLE jini.message_reports FROM jini_purge"
    )
    op.drop_constraint(op.f(CLOSED), reports, schema="jini", type_="check")
    # Un texte déjà effacé reste vide : il ne revient pas.
    op.execute(
        "UPDATE jini.message_reports SET reason = '', outcome = '' WHERE erased_at IS NOT NULL"
    )
    op.create_check_constraint(
        op.f(CLOSED), reports, "(closed_at IS NULL) = (outcome IS NULL)", schema="jini"
    )
    op.alter_column(reports, "reason", nullable=False, schema="jini")
    op.drop_column(reports, "erased_at", schema="jini")

    people = "conversation_participants"
    op.drop_column(people, "left_name", schema="jini")
    op.drop_column(people, "left_seq", schema="jini")
    op.drop_column(people, "joined_seq", schema="jini")

    devices = "push_subscriptions"
    op.execute("REVOKE ALL ON TABLE jini.push_subscriptions FROM jini_purge")
    op.drop_constraint(
        op.f("ck_push_subscriptions_web_has_keys"), devices, schema="jini", type_="check"
    )
    op.drop_constraint(
        op.f("ck_push_subscriptions_kind_known"), devices, schema="jini", type_="check"
    )
    # Sans les clés du Web Push, la version précédente ne saurait pas joindre l'appareil ; il se
    # réenregistre à la connexion suivante.
    op.execute("DELETE FROM jini.push_subscriptions WHERE kind <> 'web'")
    op.alter_column(devices, "auth_secret", nullable=False, schema="jini")
    op.alter_column(devices, "public_key", nullable=False, schema="jini")
    op.drop_column(devices, "kind", schema="jini")
    op.drop_column(devices, "session_id", schema="jini")
