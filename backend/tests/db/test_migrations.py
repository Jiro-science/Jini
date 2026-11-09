"""Chaque migration s'applique puis s'annule (ADR-0003), une révision à la fois."""

from typing import Any

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect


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
