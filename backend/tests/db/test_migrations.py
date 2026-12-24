"""Chaque migration s'applique puis s'annule (ADR-0003), une révision à la fois."""

import uuid
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect, text


def test_each_migration_applies_and_reverts(
    alembic_config: Config, migrator_engine: Engine
) -> None:
    revisions = list(reversed(list(ScriptDirectory.from_config(alembic_config).walk_revisions())))
    command.downgrade(alembic_config, "base")

    for revision in revisions:
        command.upgrade(alembic_config, revision.revision)
        command.downgrade(alembic_config, revision.down_revision or "base")
        command.upgrade(alembic_config, revision.revision)

    tables = inspect(migrator_engine).get_table_names(schema="jini")
    assert "demo_notes" in tables


def test_new_team_colors_fall_back_to_green(
    alembic_config: Config, migrator_engine: Engine
) -> None:
    """0055 : la liste s'élargit sans toucher aux équipes ; l'annuler remet les nouvelles
    couleurs sur le vert et laisse les autres."""
    command.upgrade(alembic_config, "0054")
    names = {"amber": "Essai ambre", "orange": "Essai orange", "teal": "Essai bleu-vert"}

    def add(color: str) -> None:
        with migrator_engine.begin() as c:
            c.execute(
                text(
                    "INSERT INTO jini.message_teams (kind, name, color, created_at) "
                    "VALUES ('shared', :n, :c, now())"
                ),
                {"n": names[color], "c": color},
            )

    def colors() -> dict[str, str]:
        with migrator_engine.connect() as c:
            rows = c.execute(
                text("SELECT name, color FROM jini.message_teams WHERE name = ANY(:n)"),
                {"n": list(names.values())},
            )
            return {name: color for name, color in rows}

    try:
        add("amber")
        command.upgrade(alembic_config, "0055")
        assert colors() == {"Essai ambre": "amber"}
        add("orange")
        add("teal")
        command.downgrade(alembic_config, "0054")
        assert colors() == {
            "Essai ambre": "amber",
            "Essai orange": "green",
            "Essai bleu-vert": "green",
        }
    finally:
        with migrator_engine.begin() as c:
            c.execute(
                text("DELETE FROM jini.message_teams WHERE name = ANY(:n)"),
                {"n": list(names.values())},
            )
        command.upgrade(alembic_config, "head")


def test_automatic_teams_become_manual_again(
    alembic_config: Config, migrator_engine: Engine
) -> None:
    """0057 : une équipe existante reste manuelle ; l'annuler garde les membres du moment, entrés
    par la règle compris."""
    command.downgrade(alembic_config, "0056")
    ids = {"u": uuid.uuid4(), "t": uuid.uuid4()}
    try:
        with migrator_engine.begin() as c:
            c.execute(
                text("INSERT INTO jini.users (id, idp_subject) VALUES (:u, 'essai-0057')"), ids
            )
            c.execute(
                text(
                    "INSERT INTO jini.message_teams (id, kind, name, color, created_at) "
                    "VALUES (:t, 'shared', 'Essai', 'green', now())"
                ),
                ids,
            )
        command.upgrade(alembic_config, "0057")
        with migrator_engine.begin() as c:
            old = c.execute(
                text("SELECT rule, rule_departments FROM jini.message_teams WHERE id = :t"), ids
            ).one()
            assert tuple(old) == (None, [])
            c.execute(text("UPDATE jini.message_teams SET rule = 'employees' WHERE id = :t"), ids)
            c.execute(
                text(
                    "INSERT INTO jini.message_team_members "
                    "(team_id, user_id, added_by, added_at, by_rule) "
                    "VALUES (:t, :u, :u, now(), true)"
                ),
                ids,
            )
        command.downgrade(alembic_config, "0056")
        with migrator_engine.connect() as c:
            kept = text(
                "SELECT count(*) FROM jini.message_team_members "
                "WHERE team_id = :t AND removed_at IS NULL"
            )
            assert c.scalar(kept, ids) == 1
    finally:
        with migrator_engine.begin() as c:
            c.execute(text("DELETE FROM jini.message_team_members WHERE team_id = :t"), ids)
            c.execute(text("DELETE FROM jini.message_teams WHERE id = :t"), ids)
            c.execute(text("DELETE FROM jini.users WHERE id = :u"), ids)
        command.upgrade(alembic_config, "head")


def test_an_authors_cancellation_becomes_a_refusal_again(
    alembic_config: Config, migrator_engine: Engine
) -> None:
    """0059 : l'annuler garde l'arrêt de la dépense, son motif et son auteur, en refus ; sans
    cela, l'ancien code la remettrait à valider."""
    command.upgrade(alembic_config, "head")
    ids = {k: uuid.uuid4() for k in ("u", "d", "c", "e")}
    try:
        with migrator_engine.begin() as c:
            for sql in (
                "INSERT INTO jini.users (id, idp_subject) VALUES (:u, 'essai-0059')",
                "INSERT INTO jini.departments (id, code, name) VALUES (:d, 'E59', 'Essai 0059')",
                "INSERT INTO jini.expense_categories (id, name, created_by, created_at) "
                "VALUES (:c, 'Essai 0059', :u, now())",
                "INSERT INTO jini.expenses (id, author_id, department_id, category_id, "
                "amount_original, currency, amount_xaf, spent_on, description, rationale, "
                "paid_by, submitted_at) VALUES (:e, :u, :d, :c, 1000, 'XAF', 1000, "
                "'2026-11-10', 'Essai', 'Essai', 'employee', now())",
                "INSERT INTO jini.expense_events (id, expense_id, actor_id, kind, reason, "
                "occurred_at) VALUES (gen_random_uuid(), :e, :u, 'cancelled', 'En double', now())",
            ):
                c.execute(text(sql), ids)
        command.downgrade(alembic_config, "0058")
        with migrator_engine.connect() as c:
            kept = c.execute(
                text("SELECT kind, reason, actor_id FROM jini.expense_events WHERE expense_id=:e"),
                ids,
            ).one()
        assert tuple(kept) == ("rejected", "En double", ids["u"])
    finally:
        with migrator_engine.begin() as c:
            for table, key, value in (
                ("expense_events", "expense_id", "e"),
                ("expenses", "id", "e"),
                ("expense_categories", "id", "c"),
                ("departments", "id", "d"),
                ("users", "id", "u"),
            ):
                c.execute(text(f"DELETE FROM jini.{table} WHERE {key} = :{value}"), ids)  # noqa: S608
        command.upgrade(alembic_config, "head")


def test_reading_preferences_keep_the_read_receipts(
    alembic_config: Config, migrator_engine: Engine
) -> None:
    """0056 : la ligne d'une personne prend les valeurs habituelles ; l'annuler ne perd que les
    nouveaux choix, jamais le réglage du « Vu »."""
    command.downgrade(alembic_config, "0055")
    user = uuid.uuid4()
    mine = {"u": user}

    def one(sql: str) -> tuple[object, ...]:
        with migrator_engine.connect() as c:
            return tuple(c.execute(text(sql), mine).one())

    kept = "SELECT read_receipts FROM jini.messaging_preferences WHERE user_id = :u"
    try:
        with migrator_engine.begin() as c:
            c.execute(
                text("INSERT INTO jini.users (id, idp_subject) VALUES (:u, 'essai-0056')"), mine
            )
            c.execute(
                text(
                    "INSERT INTO jini.messaging_preferences (user_id, read_receipts) "
                    "VALUES (:u, false)"
                ),
                mine,
            )
        command.upgrade(alembic_config, "0056")
        assert one(
            "SELECT read_receipts, enter_sends, density, opening, show_excerpt, show_time, folded "
            "FROM jini.messaging_preferences WHERE user_id = :u"
        ) == (False, True, "airy", "last_read", True, True, [])
        with migrator_engine.begin() as c:
            c.execute(
                text(
                    "UPDATE jini.messaging_preferences "
                    "SET density = 'compact', folded = '{quick}' WHERE user_id = :u"
                ),
                mine,
            )
        command.downgrade(alembic_config, "0055")
        assert one(kept) == (False,)
    finally:
        with migrator_engine.begin() as c:
            c.execute(text("DELETE FROM jini.messaging_preferences WHERE user_id = :u"), mine)
            c.execute(text("DELETE FROM jini.users WHERE id = :u"), mine)
        command.upgrade(alembic_config, "head")


def test_models_match_migrations(
    alembic_config: Config, migrator_engine: Engine, migrated_db: None
) -> None:
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from jini.db.models import Base

    with migrator_engine.connect() as connection:
        context = MigrationContext.configure(
            connection, opts={"include_schemas": True, "version_table_schema": "jini"}
        )
        differences = [
            d
            for d in compare_metadata(context, Base.metadata)
            if not (d[0] == "remove_table" and d[1].name == "alembic_version")
        ]

    assert _without_false_schema_diffs(differences) == [], (
        "Une migration manque pour refléter les modèles"
    )


def _fk_key(constraint: Any) -> tuple[str | None, str, tuple[str, ...], str]:
    return (
        constraint.name,
        constraint.parent.name,
        tuple(c.name for c in constraint.columns),
        constraint.referred_table.name,
    )


def _without_false_schema_diffs(differences: list[Any]) -> list[Any]:
    """Le rôle des migrations a `search_path = jini` : PostgreSQL relit alors une clé étrangère
    vers `jini.users` comme `users`, sans schéma. Une paire « retirer / ajouter » de la même
    contrainte (même nom, mêmes colonnes, même table cible) n'est donc pas un écart réel."""
    removed = {_fk_key(d[1]) for d in differences if d[0] == "remove_fk"}
    added = {_fk_key(d[1]) for d in differences if d[0] == "add_fk"}
    identical = removed & added
    return [
        d
        for d in differences
        if not (d[0] in ("remove_fk", "add_fk") and _fk_key(d[1]) in identical)
    ]
