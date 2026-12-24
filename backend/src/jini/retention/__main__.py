"""Commande de conservation : `python -m jini.retention`."""

from datetime import UTC, datetime

from sqlalchemy import create_engine

from jini.config import get_settings
from jini.log_config import configure_logging
from jini.retention import run_retention


def main() -> None:
    configure_logging()
    settings = get_settings()
    now = datetime.now(UTC)
    app_engine = create_engine(settings.app_database_url(), hide_parameters=True)
    purge_engine = create_engine(settings.purge_database_url(), hide_parameters=True)
    try:
        run_retention(app_engine, purge_engine, settings, now)
    finally:
        app_engine.dispose()
        purge_engine.dispose()


if __name__ == "__main__":
    main()
