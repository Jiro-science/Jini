"""Rafale de requêtes (trouvé sur la démo le 24/12/2026 : cinquante messages au même instant).

Une requête garde sa connexion entre ses étapes, et chaque étape prend un fil. Sans limite à
l'entrée, les requêtes en attente d'une connexion occupaient tous les fils : celles qui en avaient
une n'avançaient plus, et tout échouait au bout de trente secondes."""

import asyncio
import time
from typing import Annotated, Any

import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from jini.config import Settings
from jini.db import session as db_module
from jini.db.session import db_session

DB = Annotated[Session, Depends(db_session, scope="function")]


async def _get(app: FastAPI) -> int:
    statuses: list[int] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Any) -> None:
        if message["type"] == "http.response.start":
            statuses.append(message["status"])

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": [],
    }
    await app(scope, receive, send)
    return statuses[0]


def test_a_burst_of_requests_is_served(settings: Settings) -> None:
    app = FastAPI()
    app.state.settings = settings

    def first_step(db: DB) -> None:
        db.execute(text("select pg_sleep(0.01)"))

    @app.get("/", dependencies=[Depends(first_step)])
    def second_step(db: DB) -> int:
        return int(db.scalar(text("select 1")) or 0)

    async def burst() -> list[int]:
        return await asyncio.gather(*(_get(app) for _ in range(200)))

    started = time.monotonic()
    assert asyncio.run(burst()) == [200] * 200
    # Loin du délai d'attente d'une connexion (30 s) : personne n'a été bloqué.
    assert time.monotonic() - started < 15
    app.state.engine.dispose()


def test_a_server_without_a_free_slot_says_so(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Une réponse claire et passagère (503), jamais une erreur interne."""
    monkeypatch.setattr(db_module, "REQUEST_SLOTS", 1)
    monkeypatch.setattr(db_module, "SLOT_TIMEOUT_SECONDS", 0.05)
    app = FastAPI()
    app.state.settings = settings

    @app.get("/")
    def slow(db: DB) -> None:
        db.execute(text("select pg_sleep(0.5)"))

    async def two() -> list[int]:
        return await asyncio.gather(_get(app), _get(app))

    assert sorted(asyncio.run(two())) == [200, 503]
    app.state.engine.dispose()
