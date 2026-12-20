"""Accès à la base pour les routes : une session SQLAlchemy par requête, rôle applicatif.

Le moteur est créé au premier usage : une application sans route de base (tests du socle HTTP)
démarre sans base.
"""

import threading
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from jini.config import Settings

_lock = threading.Lock()


def engine_for(settings: Settings, state: object) -> Engine:
    with _lock:
        engine: Engine | None = getattr(state, "engine", None)
        if engine is None:
            engine = create_engine(settings.app_database_url(), pool_pre_ping=True)
            state.engine = engine  # type: ignore[attr-defined]
        return engine


def db_session(request: Request) -> Iterator[Session]:
    """Dépendance FastAPI : la transaction est validée si la route réussit, annulée sinon.

    À déclarer avec `scope="function"` : la transaction est alors validée **avant** l'envoi de la
    réponse. Par défaut, FastAPI la validerait après : la personne lirait « enregistré » alors que
    l'écriture peut encore échouer, et la requête suivante pourrait ne pas la voir. Un test refuse
    tout oubli (`test_db_session_scope.py`)."""
    engine = engine_for(request.app.state.settings, request.app.state)
    with Session(engine, expire_on_commit=False) as session:
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
