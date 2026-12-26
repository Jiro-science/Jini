"""Couture 1 (API HTTP) : socle de sécurité HTTP (ticket #10, SPEC §10.5)."""

import asyncio
import io
import json
import logging
import re
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from pydantic import BaseModel
from starlette.requests import ClientDisconnect

from jini.config import Settings
from jini.http.rate_limit import RateLimit
from jini.http.request import RequestHandling
from jini.identity.permissions import PUBLIC
from jini.log_config import configure_logging
from jini.main import create_app


def _client() -> TestClient:
    return TestClient(create_app(Settings()), raise_server_exceptions=False)


def test_api_responses_carry_security_headers() -> None:
    response = _client().get("/api/health")

    headers = response.headers
    assert headers["strict-transport-security"] == "max-age=63072000; includeSubDomains"
    assert headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["cross-origin-opener-policy"] == "same-origin"
    assert headers["cross-origin-resource-policy"] == "same-origin"
    assert headers["cache-control"] == "no-store"


ATTACKER_ORIGIN = "https://attacker.example"


def test_cors_closed_no_foreign_origin_allowed() -> None:
    client = _client()

    preflight = client.options(
        "/api/health",
        headers={"Origin": ATTACKER_ORIGIN, "Access-Control-Request-Method": "POST"},
    )
    read_value = client.get("/api/health", headers={"Origin": ATTACKER_ORIGIN})

    assert "access-control-allow-origin" not in preflight.headers
    assert "access-control-allow-origin" not in read_value.headers


def test_state_changing_request_from_other_origin_refused() -> None:
    response = _client().post("/api/health", headers={"Origin": ATTACKER_ORIGIN})

    assert response.status_code == 403
    assert set(response.json()) == {"detail"}


def test_state_changing_request_from_same_origin_accepted() -> None:
    client = TestClient(create_app(Settings(app_url="https://app.example.com")))

    response = client.post("/api/health", headers={"Origin": "https://app.example.com"})

    # Le contrôle d'origine laisse passer ; la route n'accepte simplement pas POST.
    assert response.status_code == 405


INTERNAL_DETAIL = "postgresql://jini_app:motdepasse@db/jini"


def _client_with_test_routes() -> TestClient:
    app = create_app(Settings())

    @app.get("/api/test/boom", dependencies=[PUBLIC])
    def boom() -> None:
        raise RuntimeError(f"Connexion impossible à {INTERNAL_DETAIL}")

    class UserInput(BaseModel):
        amount: int

    @app.post("/api/test/input", dependencies=[PUBLIC])
    def user_input(data: UserInput) -> UserInput:
        return data

    return TestClient(app, raise_server_exceptions=False)


def test_unexpected_error_generic_message_without_internal_detail(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.ERROR):
        response = _client_with_test_routes().get("/api/test/boom")

    identifier = response.headers["x-request-id"]
    assert response.status_code == 500
    assert set(response.json()) == {"detail", "request_id"}
    assert response.json()["request_id"] == identifier
    assert INTERNAL_DETAIL not in response.text
    # Le détail reste dans les journaux internes, rattaché à la même référence.
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert any(getattr(r, "request_id", None) == identifier and r.exc_info for r in errors)


def test_a_lost_connection_is_not_reported_as_a_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Un téléphone qui perd le réseau pendant l'envoi : ni erreur interne, ni trace."""

    async def lost(_scope: Any, _receive: Any, _send: Any) -> None:
        raise ClientDisconnect

    async def nothing(*_: Any) -> None:
        return None

    scope = {"type": "http", "method": "POST", "path": "/api/expenses"}
    with caplog.at_level(logging.INFO):
        asyncio.run(RequestHandling(lost)(scope, nothing, nothing))

    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
    assert [getattr(r, "status", None) for r in caplog.records if r.name == "jini.access"] == [499]


def test_validation_error_does_not_echo_input() -> None:
    sensitive_input = "900000 XAF salaire de Marie"

    response = _client_with_test_routes().post("/api/test/input", json={"amount": sensitive_input})

    assert response.status_code == 422
    assert sensitive_input not in response.text
    errors = response.json()["detail"]
    assert [e["field"] for e in errors] == ["body.amount"]
    assert all(set(e) == {"field", "message"} for e in errors)


def test_each_response_carries_a_request_id() -> None:
    first = _client().get("/api/health").headers["x-request-id"]
    second = _client().get("/api/health").headers["x-request-id"]

    assert re.fullmatch(r"[0-9a-f]{32}", first)
    assert first != second


def test_rate_limit_on_sensitive_route() -> None:
    now = [1000.0]
    limit = RateLimit(maximum=3, window_seconds=60, clock=lambda: now[0])
    app = create_app(Settings())

    @app.get("/api/test/sensitive", dependencies=[PUBLIC, Depends(limit)])
    def sensitive() -> dict[str, bool]:
        return {"ok": True}

    client = TestClient(app, client=("203.0.113.7", 50000))
    other_client = TestClient(app, client=("198.51.100.9", 50000))

    statuses = [client.get("/api/test/sensitive").status_code for _ in range(3)]
    refusal = client.get("/api/test/sensitive")

    assert statuses == [200, 200, 200]
    assert refusal.status_code == 429
    assert set(refusal.json()) == {"detail"}
    assert refusal.headers["retry-after"] == "60"
    # Chaque client a son propre compteur.
    assert other_client.get("/api/test/sensitive").status_code == 200
    # Une fois la fenêtre écoulée, le client est de nouveau servi.
    now[0] += 61
    assert client.get("/api/test/sensitive").status_code == 200


def _rate_limited_route(limit: RateLimit) -> Callable[[str], int]:
    """Application avec une route limitée ; renvoie « adresse → statut de la réponse »."""
    app = create_app(Settings())

    @app.get("/api/test/sensitive", dependencies=[PUBLIC, Depends(limit)])
    def sensitive() -> dict[str, bool]:
        return {"ok": True}

    def call(address: str) -> int:
        return TestClient(app, client=(address, 50000)).get("/api/test/sensitive").status_code

    return call


def test_rate_limiter_prunes_stale_clients_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """Une avalanche d'adresses ne remet pas à zéro le compteur d'un client encore actif
    tant que des compteurs périmés suffisent à libérer la place."""
    monkeypatch.setattr("jini.http.rate_limit.MAX_KEYS", 3)
    now = [1000.0]
    limit = RateLimit(maximum=1, window_seconds=60, clock=lambda: now[0])
    call = _rate_limited_route(limit)

    # Le client 1 est le plus ancien inscrit mais reste actif ; le client 2 devient périmé.
    assert [call("192.0.2.1"), call("192.0.2.2")] == [200, 200]
    now[0] += 61
    assert call("192.0.2.1") == 200
    assert [call("192.0.2.3"), call("192.0.2.4")] == [200, 200]
    # Le 4e client a dépassé la borne : seul le client périmé a été retiré, pas le plus ancien.
    assert set(limit._calls) == {"192.0.2.1", "192.0.2.3", "192.0.2.4"}
    # Les clients actifs gardent leur compteur : ils restent limités.
    assert call("192.0.2.1") == 429
    assert call("192.0.2.4") == 429


def test_rate_limiter_memory_bounded_even_if_all_clients_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("jini.http.rate_limit.MAX_KEYS", 3)
    limit = RateLimit(maximum=5, window_seconds=60, clock=lambda: 1000.0)
    call = _rate_limited_route(limit)

    assert all(call(f"198.51.100.{i}") == 200 for i in range(1, 11))
    # Aucun compteur n'est périmé : les plus anciens sont retirés, la mémoire reste bornée.
    assert len(limit._calls) == 3
    assert set(limit._calls) == {"198.51.100.8", "198.51.100.9", "198.51.100.10"}


@pytest.fixture
def logs() -> Iterator[io.StringIO]:
    root = logging.getLogger()
    before = (list(root.handlers), root.level)
    stream = io.StringIO()
    configure_logging(stream)
    yield stream
    root.handlers, root.level = before[0], before[1]


def _lines(stream: io.StringIO) -> list[dict[str, object]]:
    return [json.loads(line) for line in stream.getvalue().splitlines() if line.strip()]


def test_structured_access_log_without_url_parameters(logs: io.StringIO) -> None:
    response = _client().get("/api/health?jeton=abc123secret")

    access_lines = [line for line in _lines(logs) if line["logger"] == "jini.access"]
    assert len(access_lines) == 1
    line = access_lines[0]
    assert line["method"] == "GET"
    assert line["path"] == "/api/health"
    assert line["status"] == 200
    assert line["request_id"] == response.headers["x-request-id"]
    assert isinstance(line["duration_ms"], int | float)
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", str(line["timestamp"]))
    assert "abc123secret" not in logs.getvalue()


@pytest.mark.parametrize(
    "path",
    [
        "/api/sign/{t}",
        "/api/sign/{t}/document",
        "/api/signup/{t}",
        "/api/verify/{t}",
        "/api/files/download/{t}",
        "/api/vault/download/{t}",
        "/api/signatures/download/{t}",
        "/api/signatures/00000000-0000-0000-0000-000000000000/download/{t}",
    ],
)
def test_tokens_in_the_path_never_reach_the_access_log(logs: io.StringIO, path: str) -> None:
    """Audit M1 : un jeton porté par le chemin n'est jamais écrit dans `jini.access`."""
    secret = uuid.uuid4().hex + uuid.uuid4().hex
    _client().get(path.format(t=secret))
    [line] = [line for line in _lines(logs) if line["logger"] == "jini.access"]
    assert line["path"] == path.format(t="***")
    assert secret not in logs.getvalue()


def test_tokens_are_redacted_in_logs(logs: io.StringIO) -> None:
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.c2lnbmF0dXJlLWZhdXNzZQ"

    logging.getLogger("jini.essai").warning("Authorization: Bearer %s reçu", jwt)
    logging.getLogger("jini.essai").warning("jeton %s", jwt)

    content = logs.getvalue()
    assert jwt not in content
    assert content.count("[masqué]") == 2


def test_secrets_in_error_traces_are_redacted(logs: io.StringIO) -> None:
    _client_with_test_routes().get("/api/test/boom")
    logging.getLogger("jini.essai").warning("connexion password=Tr3sS3cret! et token=abcd1234")

    content = logs.getvalue()
    assert "motdepasse" not in content
    assert "Tr3sS3cret!" not in content
    assert "abcd1234" not in content
    assert "postgresql://[masqué]@db/jini" in content


def test_cross_site_state_changing_request_refused_even_without_origin() -> None:
    response = _client().post("/api/health", headers={"Sec-Fetch-Site": "cross-site"})

    assert response.status_code == 403


def test_origin_with_default_port_recognised() -> None:
    client = TestClient(create_app(Settings(app_url="https://app.example.com")))

    response = client.post("/api/health", headers={"Origin": "https://APP.example.com:443"})

    assert response.status_code == 405
