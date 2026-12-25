"""Temps réel de la messagerie : PostgreSQL (`LISTEN`) vers les navigateurs (SSE).

SSE plutôt que WebSocket (ADR-0053, essai de l'étape A) : une route SSE est une route ordinaire,
donc soumise au refus par défaut, aux permissions et aux en-têtes de sécurité ; le navigateur
reconnecte seul ; et la messagerie n'a besoin que d'un sens, l'envoi passant par l'API.

Un événement ne porte que des identifiants : le navigateur relit ensuite par l'API, qui revérifie
les droits. Les destinataires sont **recalculés en base à chaque événement** : une personne
retirée ne reçoit plus rien, connexion ouverte comprise.
La présence vit ici, en mémoire, sans aucun historique. Limite assumée, comme `RateLimit` : un
seul processus d'API aujourd'hui.
"""

import asyncio
import json
import logging
import threading
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

import psycopg
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from jini.messaging import service
from jini.messaging.models import MessagingPreference

logger = logging.getLogger("jini.messaging")

MAX_STREAMS_PER_USER = 8
MAX_WAITING_EVENTS = 200
# Événement interne : la file a débordé ou l'écoute a été coupée, le navigateur relit tout.
# Le canal de `service.CHANNEL`, écrit en toutes lettres : jamais de SQL assemblé.
LISTEN = "LISTEN jini_messaging"
RESYNC = json.dumps({"kind": "resync"})
ALIVE = json.dumps({"kind": "alive"})


class Stream:
    """Connexion ouverte d'un navigateur."""

    def __init__(self, user_id: uuid.UUID, loop: asyncio.AbstractEventLoop) -> None:
        self.user_id = user_id
        self.loop = loop
        self.events: asyncio.Queue[str] = asyncio.Queue(MAX_WAITING_EVENTS)

    def _put(self, event: str) -> None:
        try:
            self.events.put_nowait(event)
        except asyncio.QueueFull:
            while not self.events.empty():
                self.events.get_nowait()
            self.events.put_nowait(RESYNC)

    def push(self, event: str) -> None:
        try:
            self.loop.call_soon_threadsafe(self._put, event)
        except RuntimeError:
            logger.debug("Connexion déjà fermée")


class Hub:
    def __init__(self, engine: Engine, clock: Callable[[], datetime]) -> None:
        self._engine = engine
        self._clock = clock
        self._lock = threading.Lock()
        self._streams: dict[uuid.UUID, list[Stream]] = {}
        self._stop = threading.Event()
        self._listener: threading.Thread | None = None

    # --- Connexions et présence ---

    def open(self, user_id: uuid.UUID, loop: asyncio.AbstractEventLoop) -> Stream | None:
        """Nouvelle connexion ; None au-delà de la limite par personne."""
        stream = Stream(user_id, loop)
        with self._lock:
            mine = self._streams.setdefault(user_id, [])
            if len(mine) >= MAX_STREAMS_PER_USER:
                return None
            mine.append(stream)
            arrived = len(mine) == 1
            if self._listener is None:
                self._listener = threading.Thread(
                    target=self._listen, name="messaging-listener", daemon=True
                )
                self._listener.start()
        if arrived:
            self._presence_changed()
        return stream

    def close(self, stream: Stream) -> None:
        with self._lock:
            mine = self._streams.get(stream.user_id, [])
            if stream in mine:
                mine.remove(stream)
            gone = not mine
            if gone:
                self._streams.pop(stream.user_id, None)
        if gone:
            self._presence_changed()

    def online(self) -> frozenset[uuid.UUID]:
        with self._lock:
            return frozenset(self._streams)

    def _presence_changed(self) -> None:
        """Sans dire qui : chacun relit la présence des seules personnes à qui il peut écrire."""
        self._send(self.online(), json.dumps({"kind": "presence"}))

    def _send(self, users: frozenset[uuid.UUID] | set[uuid.UUID], event: str) -> None:
        with self._lock:
            streams = [s for uid in users for s in self._streams.get(uid, [])]
        for stream in streams:
            stream.push(event)

    # --- Écoute de PostgreSQL ---

    def deliver(self, payload: str) -> None:
        event: dict[str, Any] = json.loads(payload)
        online = self.online()
        if not online:
            return
        if to := event.pop("to", None):
            self._send({uuid.UUID(to)}, json.dumps(event))
            return
        with Session(self._engine) as db:
            allowed = service.readers(db, uuid.UUID(event["conversation"]), self._clock(), online)
            if event["kind"] == "typing":
                # Réciproque : qui ne dit pas qu'il écrit ne le voit pas des autres.
                allowed -= set(
                    db.scalars(
                        select(MessagingPreference.user_id).where(
                            MessagingPreference.user_id.in_(allowed),
                            MessagingPreference.show_typing.is_(False),
                        )
                    )
                )
            elif event["kind"] == "message" and allowed:
                service.received(db, allowed)
                db.commit()
        # Personne retirée : prévenue elle-même, sans rien d'autre que « relisez votre liste ».
        if removed := event.pop("removed", None):
            self._send({uuid.UUID(removed)}, RESYNC)
        self._send(allowed, json.dumps(event))

    def _listen(self) -> None:
        url = self._engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
        while not self._stop.is_set():
            try:
                with psycopg.connect(url, autocommit=True) as connection:
                    connection.execute(LISTEN)
                    # Ce qui s'est passé pendant une coupure n'est pas rejoué : tout relire.
                    self._send(self.online(), RESYNC)
                    while not self._stop.is_set():
                        for notification in connection.notifies(timeout=1.0):
                            self._deliver_safely(notification.payload)
            except psycopg.Error as exc:
                logger.warning("Écoute de la messagerie interrompue : %s", type(exc).__name__)
                self._stop.wait(2)

    def _deliver_safely(self, payload: str) -> None:
        try:
            self.deliver(payload)
        except Exception as exc:
            # Un événement illisible n'arrête pas l'écoute ; son contenu n'est pas journalisé.
            logger.error("Événement de messagerie non remis : %s", type(exc).__name__)

    def stop(self) -> None:
        self._stop.set()
        listener = self._listener
        if listener is not None:
            listener.join(timeout=5)
