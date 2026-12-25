"""Une lecture ne relit pas deux fois la même règle ; une écriture relit toujours (#247)."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from jini.db import reading
from jini.db.session import db_session

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)


class Counter:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> int:
        self.calls += 1
        return self.calls


def test_a_session_that_may_write_always_reads_again(app_engine: Engine) -> None:
    load = Counter()
    with Session(app_engine) as db:
        assert [reading.once(db, "k", load) for _ in range(3)] == [1, 2, 3]


def test_a_reading_session_reads_once_per_key(app_engine: Engine) -> None:
    load = Counter()
    with Session(app_engine) as db:
        reading.begin(db)
        assert [reading.once(db, "k", load) for _ in range(3)] == [1, 1, 1]
        assert reading.once(db, ("k", "autre"), load) == 2


def test_another_request_starts_from_nothing(app_engine: Engine) -> None:
    load = Counter()
    for expected in (1, 2):
        with Session(app_engine) as db:
            reading.begin(db)
            assert reading.once(db, "k", load) == expected


@pytest.mark.parametrize("change", ["commit", "rollback", "statement"])
def test_any_change_forgets_what_was_read(app_engine: Engine, change: str) -> None:
    load = Counter()
    with Session(app_engine) as db:
        reading.begin(db)
        db.execute(text("SELECT 1"))
        reading.once(db, "k", load)
        if change == "commit":
            db.commit()
        elif change == "rollback":
            db.rollback()
        else:
            db.execute(text("UPDATE jini.users SET status = status WHERE false"))
        assert reading.once(db, "k", load) == 2


def test_another_instant_is_read_again(app_engine: Engine) -> None:
    load = Counter()
    with Session(app_engine) as db:
        reading.begin(db)
        reading.once(db, "k", load, NOW)
        assert reading.once(db, "k", load, NOW + timedelta(milliseconds=50)) == 1
        assert reading.once(db, "k", load, NOW + timedelta(days=1)) == 2


@pytest.mark.parametrize(("method", "kept"), [("GET", True), ("POST", False), ("DELETE", False)])
def test_only_a_reading_request_keeps_what_it_read(
    settings: object, app_engine: Engine, method: str, kept: bool
) -> None:
    app = FastAPI()
    app.state.settings = settings
    app.state.engine = app_engine

    @app.api_route("/x", methods=["GET", "POST", "DELETE"])
    def route(request: Request) -> bool:
        generator = db_session(request, None)
        db = next(generator)
        load = Counter()
        reading.once(db, "k", load)
        again = reading.once(db, "k", load) == 1
        generator.close()
        return again

    assert TestClient(app).request(method, "/x").json() is kept
