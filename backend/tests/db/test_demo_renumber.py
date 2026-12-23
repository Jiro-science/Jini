"""Démo Render : une base déjà en ligne reçoit les migrations de `main` sans rien perdre."""

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text

from jini.demo.renumber import renumber

VERSION = text("SELECT version_num FROM jini.alembic_version")


def test_a_demo_database_from_before_catches_up(
    alembic_config: Config, migrator_engine: Engine
) -> None:
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "0040")
    with migrator_engine.begin() as c:
        # Comme sur Render : le suivi de la démo est là, la base se dit à « 0041 ».
        c.execute(text("CREATE TABLE jini.demo_fixture_runs (id uuid PRIMARY KEY)"))
        c.execute(text("INSERT INTO jini.demo_fixture_runs VALUES (gen_random_uuid())"))
        c.execute(text("UPDATE jini.alembic_version SET version_num = '0041'"))
    try:
        with migrator_engine.begin() as c:
            assert renumber(c)
            assert c.scalar(VERSION) == "0040"
        command.upgrade(alembic_config, "head")
        with migrator_engine.begin() as c:
            assert c.scalar(VERSION) == "0054"
            assert c.scalar(text("SELECT count(*) FROM jini.demo_fixture_runs")) == 1
            assert c.scalar(text("SELECT to_regclass('jini.message_teams')")) is not None
            # À jour : un redémarrage ne change plus rien.
            assert not renumber(c)
    finally:
        with migrator_engine.begin() as c:
            late = c.scalar(VERSION) == "0054"
        if late:
            command.downgrade(alembic_config, "0053")
        with migrator_engine.begin() as c:
            c.execute(text("DROP TABLE IF EXISTS jini.demo_fixture_runs"))
            if c.scalar(VERSION) == "0053":
                c.execute(text("UPDATE jini.alembic_version SET version_num = '0052'"))
        command.downgrade(alembic_config, "base")
        command.upgrade(alembic_config, "head")


def test_a_database_that_follows_main_is_left_alone(
    migrator_engine: Engine, migrated_db: None
) -> None:
    with migrator_engine.begin() as c:
        before = c.scalar(VERSION)
        assert not renumber(c)
        assert c.scalar(VERSION) == before
