"""Configuration TLS PostgreSQL : mode transmis aux URLs SQLAlchemy."""

import pytest
from pydantic import SecretStr, ValidationError

from jini.config import Settings


def test_database_urls_default_to_local_ssl_disabled() -> None:
    settings = Settings(_env_file=None, db_app_password=SecretStr("app"))

    assert settings.app_database_url().query == {"sslmode": "disable"}


def test_database_urls_can_require_ssl_for_render() -> None:
    settings = Settings(
        _env_file=None,
        db_sslmode="require",
        db_app_password=SecretStr("app"),
        db_migrator_password=SecretStr("migrator"),
        db_purge_password=SecretStr("purge"),
    )

    assert settings.app_database_url().query == {"sslmode": "require"}
    assert settings.migrator_database_url().query == {"sslmode": "require"}
    assert settings.purge_database_url().query == {"sslmode": "require"}


def test_database_ssl_mode_rejects_unreviewed_values() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, db_sslmode="verify-full")
