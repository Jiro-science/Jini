"""Failles de l'audit du 24 décembre 2026 (docs/security), devenues des tests permanents."""

import ast
import asyncio
import io
import json
import logging
import time
from pathlib import Path
from typing import Any

import file_samples as samples
import httpx2 as httpx
import pytest
from sqlalchemy import Engine, text

import jini
from jini.db import session as db_module
from jini.files import routes as files
from jini.identity import oidc
from jini.log_config import JsonFormatter

from .capital_support import Team
from .test_files import store as store
from .test_messaging import Chat
from .test_messaging import chat as chat
from .test_messaging import shares as shares
from .test_messaging_automatic_teams import _automatic, _exclude

# --- H1 : des envois très lents bloquaient Jini pour tout le monde ---


async def _call(app: Any, method: str, path: str, headers: dict[str, str], body: Any) -> int:
    """Un appel dont on maîtrise le débit : `body` attend ce qu'il veut avant de répondre."""
    statuses: list[int] = []

    async def send(message: Any) -> None:
        if message["type"] == "http.response.start":
            statuses.append(message["status"])

    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "client": ("127.0.0.1", 1),
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
    }
    await app(scope, body, send)
    return statuses[0]


def _headers(team: Team, sub: str) -> dict[str, str]:
    client, csrf = team.as_(sub)
    cookies = "; ".join(f"{c.name}={c.value}" for c in client.cookies.jar)
    return {"host": "localhost", "cookie": cookies, **csrf}


@pytest.mark.parametrize("path", ["/api/files", "/api/messaging/attachments"])
def test_slow_uploads_do_not_hold_the_server(
    application: Any, chat: Chat, store: Any, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setattr(db_module, "REQUEST_SLOTS", 2)
    monkeypatch.setattr(db_module, "SLOT_TIMEOUT_SECONDS", 2.0)
    slow = {**_headers(chat.team, chat.team.employee), "x-file-name": "recu.pdf"}
    other = _headers(chat.team, chat.team.finance)

    async def scenario() -> tuple[int, list[int]]:
        go_on = asyncio.Event()

        async def late() -> dict[str, Any]:
            await go_on.wait()
            return {"type": "http.request", "body": samples.PDF, "more_body": False}

        async def empty() -> dict[str, Any]:
            return {"type": "http.request", "body": b"", "more_body": False}

        uploads = [
            asyncio.create_task(_call(application, "POST", path, slow, late)) for _ in range(6)
        ]
        await asyncio.sleep(1)
        during = await _call(application, "GET", "/api/me", other, empty)
        go_on.set()
        return during, await asyncio.gather(*uploads)

    during, uploads = asyncio.run(scenario())
    assert during == 200
    # Lents, mais tous aboutis.
    assert uploads == [201] * 6


def test_a_silent_upload_is_given_up(
    application: Any, chat: Chat, store: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(files, "UPLOAD_SILENCE_SECONDS", 0.2)
    slow = {**_headers(chat.team, chat.team.employee), "x-file-name": "recu.pdf"}

    async def never() -> dict[str, Any]:
        await asyncio.sleep(60)
        raise AssertionError

    started = time.monotonic()
    assert asyncio.run(_call(application, "POST", "/api/files", slow, never)) == 400
    assert time.monotonic() - started < 10


# --- H2 : Zitadel lent, chaque connexion attendait à son tour ---


def test_a_slow_zitadel_is_asked_once(settings: Any) -> None:
    asked = []

    def down(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        raise httpx.ConnectTimeout("lent")

    provider = oidc.OidcProvider(settings, httpx.MockTransport(down))
    for _ in range(5):
        with pytest.raises(oidc.OidcError):
            provider.metadata()
    assert len(asked) == 1


# --- H3 : une erreur de la base recopiait les valeurs dans les journaux ---


def test_every_engine_hides_its_parameters() -> None:
    missing = []
    for path in Path(jini.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", "") == "create_engine"
                and "hide_parameters" not in [k.arg for k in node.keywords]
            ):
                missing.append(f"{path.name}:{node.lineno}")
    assert missing == []


def test_a_database_error_is_logged_without_the_values(app_engine: Engine) -> None:
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    logger = logging.Logger("essai")
    logger.addHandler(handler)
    try:
        with app_engine.begin() as c:
            # Une valeur sur plusieurs lignes ne doit pas échapper au masque.
            c.execute(
                text("INSERT INTO jini.expense_categories (name) VALUES (NULL), (:v)"),
                {"v": "x"},
            )
    except Exception:
        logger.exception("Erreur inattendue")
    line = json.loads(output.getvalue())["exception"]
    assert "NotNullViolation" in line
    assert "DETAIL: [masqué]" in line
    assert "Failing row" not in line


def test_a_value_on_several_lines_stays_hidden() -> None:
    from jini.log_config import redact

    shown = redact(
        "psycopg.errors.CheckViolation: refus\n"
        "DETAIL:  Failing row contains (1, salaire\n450000\nsecret).\n"
        "[SQL: INSERT INTO x]\n(Background on this error at: y)"
    )
    assert "450000" not in shown and "salaire" not in shown
    assert "[SQL: INSERT INTO x]" in shown


# --- H4 : le caractère nul passait par un autre type de contenu, et par le motif d'exclusion ---


@pytest.mark.parametrize(
    ("kind", "encoding"),
    [
        ("Application/JSON", "utf-8"),
        ("application/x+json; charset=utf-8", "utf-8"),
        ("application/json", "utf-16"),
    ],
)
def test_a_nul_is_refused_whatever_the_content_type(team: Team, kind: str, encoding: str) -> None:
    client, csrf = team.as_(team.finance)
    response = client.post(
        "/api/expenses/categories",
        content=json.dumps({"name": "Nul\x00caché"}).encode(encoding),
        headers={**csrf, "Content-Type": kind},
    )
    assert response.status_code == 422, response.text


def test_the_reason_of_an_exclusion_is_cleaned(chat: Chat) -> None:
    team = chat.team
    made = _automatic(chat, team.president, "everyone")
    assert _exclude(chat, team.president, made["id"], team.employee, "\x00a\x00").status_code == 422
    done = _exclude(chat, team.president, made["id"], team.employee, "Conflit\x00 grave")
    assert done.status_code == 200, done.text
