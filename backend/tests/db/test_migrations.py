"""Chaque migration s'applique puis s'annule (ADR-0003), une révision à la fois."""

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect


def test_chaque_migration_s_applique_et_s_annule(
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


def test_les_modeles_correspondent_aux_migrations(
    alembic_config: Config, migrator_engine: Engine, base_a_jour: None
) -> None:
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from jini.db.models import Base

    with migrator_engine.connect() as connexion:
        contexte = MigrationContext.configure(
            connexion, opts={"include_schemas": True, "version_table_schema": "jini"}
        )
        differences = [
            d
            for d in compare_metadata(contexte, Base.metadata)
            if not (d[0] == "remove_table" and d[1].name == "alembic_version")
        ]

    assert differences == [], "Une migration manque pour refléter les modèles"
