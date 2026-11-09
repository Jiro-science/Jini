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

_verrou = threading.Lock()


def moteur_de(settings: Settings, etat: object) -> Engine:
    with _verrou:
        moteur: Engine | None = getattr(etat, "moteur", None)
        if moteur is None:
            moteur = create_engine(settings.app_database_url(), pool_pre_ping=True)
            etat.moteur = moteur  # type: ignore[attr-defined]
        return moteur


def session_bd(requete: Request) -> Iterator[Session]:
    """Dépendance FastAPI : la transaction est validée si la route réussit, annulée sinon."""
    moteur = moteur_de(requete.app.state.settings, requete.app.state)
    with Session(moteur, expire_on_commit=False) as session:
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
