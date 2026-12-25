"""Réglages en vigueur : la configuration, remplacée par les valeurs saisies dans Jini."""

from typing import Any

from fastapi import Request
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from jini.company_settings.models import SettingChange
from jini.config import Settings
from jini.db import reading
from jini.policies.settings import BY_KEY, typed


def overrides(db: Session) -> dict[str, Any]:
    return dict(reading.once(db, "settings", lambda: _overrides(db)))


def _overrides(db: Session) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for row in db.scalars(select(SettingChange).order_by(SettingChange.seq)):
        if row.key in BY_KEY:
            found[row.key] = typed(row.key, row.value)
    return found


def tuned(db: Session, settings: Settings) -> Settings:
    """Copie de la configuration avec les réglages saisis dans Jini."""
    values = overrides(db)
    return settings.model_copy(update=values) if values else settings


def current(request: Request, db: Session) -> Settings:
    settings: Settings = request.app.state.settings
    return tuned(db, settings)


def tuned_from(engine: Engine, settings: Settings) -> Settings:
    """Pour le worker : lu à chaque passage, un changement s'applique sans redémarrage."""
    with Session(engine) as db:
        return tuned(db, settings)
