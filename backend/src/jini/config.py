"""Configuration lue depuis les variables d'environnement (jamais de secret dans le code)."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JINI_", extra="ignore")

    environment: Literal["local", "ci", "staging", "production"] = "local"
    # La documentation interactive de l'API expose la surface d'attaque : désactivée par défaut.
    api_docs_enabled: bool = False

    # Base de données. Deux rôles distincts (SPEC §10.4) :
    # - le rôle des migrations possède le schéma et exécute Alembic ;
    # - le rôle applicatif lit, insère et met à jour, sans droit DELETE.
    db_host: str = "db"
    db_port: int = 5432
    db_name: str = "jini"
    db_app_user: str = "jini_app"
    db_app_password: SecretStr | None = None
    db_migrator_user: str = "jini_migrator"
    db_migrator_password: SecretStr | None = None

    def app_database_url(self) -> URL:
        return self._url(self.db_app_user, self.db_app_password)

    def migrator_database_url(self) -> URL:
        return self._url(self.db_migrator_user, self.db_migrator_password)

    def _url(self, user: str, password: SecretStr | None) -> URL:
        if password is None:
            raise RuntimeError(f"Mot de passe de base manquant pour le rôle {user}")
        return URL.create(
            "postgresql+psycopg",
            username=user,
            password=password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
