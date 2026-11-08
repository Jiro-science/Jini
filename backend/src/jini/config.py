"""Configuration lue depuis les variables d'environnement (jamais de secret dans le code)."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JINI_", extra="ignore")

    environment: Literal["local", "ci", "staging", "production"] = "local"
    # La documentation interactive de l'API expose la surface d'attaque : désactivée par défaut.
    api_docs_enabled: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
