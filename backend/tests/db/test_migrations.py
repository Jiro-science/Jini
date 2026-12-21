"""Chaque migration s'applique puis s'annule (ADR-0003), une révision à la fois."""

from typing import Any

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect

from jini.config import Settings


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


def test_demo_fixture_tracking_tables_are_private_to_import_job(
    app_engine: Engine, migrated_db: None
) -> None:
    """L'API ne doit disposer d'aucun privilège sur l'état technique des fixtures."""
    from sqlalchemy import text

    with app_engine.connect() as connection:
        privileges = connection.execute(
            text(
                "SELECT "
                "has_table_privilege(current_user, 'jini.demo_fixture_runs', 'SELECT'), "
                "has_table_privilege(current_user, 'jini.demo_fixture_runs', 'INSERT'), "
                "has_table_privilege(current_user, 'jini.demo_fixture_runs', 'UPDATE'), "
                "has_table_privilege(current_user, 'jini.demo_fixture_steps', 'SELECT'), "
                "has_table_privilege(current_user, 'jini.demo_fixture_steps', 'INSERT'), "
                "has_table_privilege(current_user, 'jini.demo_fixture_steps', 'UPDATE')"
            )
        ).one()

    assert privileges == (False, False, False, False, False, False)


def test_demo_import_role_has_only_tracking_table_privileges(
    migrator_engine: Engine, migrated_db: None
) -> None:
    """Le rôle du job ne peut écrire que dans les tables de suivi, pas dans les données métier."""
    from sqlalchemy import text

    with migrator_engine.connect() as connection:
        role_exists = connection.execute(
            text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'jini_demo_import')")
        ).scalar_one()
        assert role_exists, "Le rôle jini_demo_import doit être initialisé dans db-test"

        privileges = connection.execute(
            text(
                "SELECT "
                "has_table_privilege('jini_demo_import', 'jini.demo_fixture_runs', 'SELECT'), "
                "has_table_privilege('jini_demo_import', 'jini.demo_fixture_runs', 'INSERT'), "
                "has_table_privilege('jini_demo_import', 'jini.demo_fixture_runs', 'UPDATE'), "
                "has_table_privilege('jini_demo_import', 'jini.demo_fixture_runs', 'DELETE'), "
                "has_table_privilege('jini_demo_import', 'jini.demo_fixture_steps', 'SELECT'), "
                "has_table_privilege('jini_demo_import', 'jini.demo_fixture_steps', 'INSERT'), "
                "has_table_privilege('jini_demo_import', 'jini.demo_fixture_steps', 'UPDATE'), "
                "has_table_privilege('jini_demo_import', 'jini.demo_fixture_steps', 'DELETE'), "
                "has_table_privilege('jini_demo_import', 'jini.users', 'SELECT'), "
                "has_table_privilege('jini_demo_import', 'jini.users', 'INSERT')"
            )
        ).one()

    assert privileges == (
        True,
        True,
        True,
        False,
        True,
        True,
        True,
        False,
        False,
        False,
    )


def test_demo_import_role_can_manage_tracking_rows_only(
    settings: Settings, migrated_db: None
) -> None:
    """Le compte dédié s'authentifie et écrit dans le suivi, sans pouvoir effacer."""
    import os

    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import URL

    password = os.environ.get("JINI_DB_DEMO_IMPORT_PASSWORD", "demo-import-test-only")
    url = URL.create(
        "postgresql+psycopg",
        username="jini_demo_import",
        password=password,
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    )
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            run_id = connection.execute(
                text(
                    "INSERT INTO jini.demo_fixture_runs "
                    "(fixture_key, fixture_version, status) "
                    "VALUES ('permission-smoke-test', 1, 'pending') RETURNING id"
                )
            ).scalar_one()
            connection.execute(
                text(
                    "INSERT INTO jini.demo_fixture_steps "
                    "(run_id, step_key, status) "
                    "VALUES (:run_id, 'profiles', 'pending')"
                ),
                {"run_id": run_id},
            )
            assert (
                connection.execute(
                    text("SELECT count(*) FROM jini.demo_fixture_steps WHERE run_id = :run_id"),
                    {"run_id": run_id},
                ).scalar_one()
                == 1
            )
            connection.execute(
                text(
                    "UPDATE jini.demo_fixture_runs SET status = 'running', "
                    "started_at = now() WHERE id = :run_id"
                ),
                {"run_id": run_id},
            )
            assert (
                connection.execute(
                    text(
                        "SELECT has_table_privilege(current_user, "
                        "'jini.demo_fixture_runs', 'DELETE')"
                    )
                ).scalar_one()
                is False
            )
            transaction.rollback()
    finally:
        engine.dispose()


def test_demo_fixture_tracking_constraints_are_installed(
    migrator_engine: Engine, migrated_db: None
) -> None:
    """Les états et leurs contraintes sont bien présents après migration."""
    inspector = inspect(migrator_engine)
    tables = set(inspector.get_table_names(schema="jini"))
    assert {"demo_fixture_runs", "demo_fixture_steps"} <= tables

    run_checks = {
        item["name"] for item in inspector.get_check_constraints("demo_fixture_runs", schema="jini")
    }
    step_checks = {
        item["name"]
        for item in inspector.get_check_constraints("demo_fixture_steps", schema="jini")
    }
    assert {
        "ck_demo_fixture_runs_fixture_version_positive",
        "ck_demo_fixture_runs_status_known",
        "ck_demo_fixture_runs_status_timestamps_consistent",
    } <= run_checks
    assert {
        "ck_demo_fixture_steps_status_known",
        "ck_demo_fixture_steps_status_timestamps_consistent",
    } <= step_checks
