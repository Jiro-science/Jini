"""Accès à la base pour les routes : une session SQLAlchemy par requête, rôle applicatif.

Le moteur est créé au premier usage : une application sans route de base (tests du socle HTTP)
démarre sans base.
"""

import asyncio
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Annotated
from weakref import WeakKeyDictionary

from fastapi import Depends, HTTPException, Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from jini.config import Settings
from jini.db import reading

_lock = threading.Lock()

# Requêtes servies en même temps ; les suivantes attendent leur tour sans occuper de fil.
REQUEST_SLOTS = 15
# Le reste des connexions sert aux tâches de fond, au direct et aux vérifications de session.
SPARE_CONNECTIONS = 10
# Au-delà, mieux vaut dire que le serveur est chargé que laisser la page attendre.
SLOT_TIMEOUT_SECONDS = 30.0

_slots: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = WeakKeyDictionary()


def engine_for(settings: Settings, state: object) -> Engine:
    with _lock:
        engine: Engine | None = getattr(state, "engine", None)
        if engine is None:
            engine = create_engine(
                settings.app_database_url(),
                pool_pre_ping=True,
                pool_size=SPARE_CONNECTIONS,
                max_overflow=REQUEST_SLOTS,
                hide_parameters=True,
            )
            state.engine = engine  # type: ignore[attr-defined]
        return engine


class _Slot:
    """La place d'une requête, qu'elle peut rendre le temps d'une longue attente."""

    def __init__(self, slots: asyncio.Semaphore) -> None:
        self._slots = slots
        self._held = False

    async def take(self) -> None:
        try:
            async with asyncio.timeout(SLOT_TIMEOUT_SECONDS):
                await self._slots.acquire()
        except TimeoutError:
            raise HTTPException(
                status_code=503,
                detail="Jini est très demandé en ce moment. Réessayez dans un instant.",
                headers={"Retry-After": "5"},
            ) from None
        self._held = True

    def give_back(self) -> None:
        if self._held:
            self._held = False
            self._slots.release()


async def request_slot(request: Request) -> AsyncIterator[None]:
    """Une place par requête, prise avant la connexion et rendue après elle.

    Une requête garde sa connexion entre ses étapes, et chaque étape prend un fil. Sans cette
    limite, une rafale occupait tous les fils à attendre une connexion, et les requêtes qui en
    avaient une ne pouvaient plus finir (`test_burst.py`)."""
    loop = asyncio.get_running_loop()
    with _lock:
        slots = _slots.setdefault(loop, asyncio.Semaphore(REQUEST_SLOTS))
    slot = _Slot(slots)
    await slot.take()
    request.state.slot = slot
    try:
        yield
    finally:
        slot.give_back()


@asynccontextmanager
async def without_slot(request: Request, db: Session) -> AsyncIterator[None]:
    """Rend la place et la connexion pendant qu'on attend la personne (l'envoi d'un fichier).

    Sinon quinze envois très lents suffisaient à bloquer Jini pour tout le monde (H1, audit du
    24/12/2026). La transaction est validée avant l'attente : à n'employer qu'avant toute écriture
    du geste lui-même."""
    slot: _Slot = request.state.slot
    await run_in_threadpool(db.commit)
    slot.give_back()
    yield
    await slot.take()


def db_session(
    request: Request, _slot: Annotated[None, Depends(request_slot, scope="function")]
) -> Iterator[Session]:
    """Dépendance FastAPI : la transaction est validée si la route réussit, annulée sinon.

    À déclarer avec `scope="function"` : la transaction est alors validée **avant** l'envoi de la
    réponse. Par défaut, FastAPI la validerait après : la personne lirait « enregistré » alors que
    l'écriture peut encore échouer, et la requête suivante pourrait ne pas la voir. Un test refuse
    tout oubli (`test_db_session_scope.py`)."""
    engine = engine_for(request.app.state.settings, request.app.state)
    with Session(engine, expire_on_commit=False) as session:
        if request.method in ("GET", "HEAD"):
            reading.begin(session)
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
