"""Mille demandes au même instant sur le vrai Jini (demandé par le porteur le 24/12/2026) :
lectures, messages et dépenses mêlés. Aucune erreur, rien de perdu, rien en double, et les chaînes
d'intégrité restent entières."""

import asyncio
import random
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from sqlalchemy import Engine, text

from jini.audit.verify import verify_all
from jini.messaging.routes import send_limit

from .capital_support import Team, together
from .test_expenses import Office, office  # noqa: F401 (décor partagé)

CALLS = 1000


def test_a_thousand_simultaneous_calls(
    application: Any,
    office: Office,  # noqa: F811
    app_engine: Engine,
) -> None:
    team = office.team
    subs = (team.finance, team.employee, office.head, team.president, office.other)
    everyone = [team.user_id(app_engine, sub) for sub in subs]
    client, csrf = team.as_(team.finance)
    group = client.post("/api/messaging/groups", json={"people": everyone[1:]}, headers=csrf)
    assert group.status_code == 201, group.text
    talk = f"/api/messaging/conversations/{group.json()['id']}"
    sessions = [team.as_(sub) for sub in subs]
    mark = uuid.uuid4().hex

    def call(i: int) -> tuple[str, str, dict[str, Any] | None]:
        # Quatre appels par personne tournent : deux lectures, un message, une dépense.
        turn = i // len(subs) % 4
        if turn == 0:
            return "GET", "/api/expenses", None
        if turn == 1:
            return "GET", f"{talk}/messages", None
        if turn == 2:
            return "POST", f"{talk}/messages", {"body": f"{mark} {i}"}
        return (
            "POST",
            "/api/expenses",
            {
                "department_id": office.tech if i % len(subs) == 4 else office.ops,
                "category_id": office.category,
                "amount": "2500",
                "spent_on": "2026-11-10",
                "description": f"{mark} {i}",
                "rationale": "Mille demandes à la fois",
                "paid_by": "company",
            },
        )

    retried: list[int] = []

    async def burst() -> list[tuple[str, int]]:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=application, raise_app_exceptions=False),
            base_url="https://jini.test",
            timeout=None,
        ) as http:

            async def one(i: int) -> tuple[str, int]:
                method, path, body = call(i)
                person, headers = sessions[i % len(sessions)]
                cookies = "; ".join(f"{c.name}={c.value}" for c in person.cookies.jar)
                while True:
                    response = await http.request(
                        method, path, json=body, headers={**headers, "Cookie": cookies}
                    )
                    if response.status_code != 503:
                        return f"{method} {path.rsplit('/', 1)[1]}", response.status_code
                    # Serveur chargé : la page renvoie d'elle-même (frontend/src/busy.ts).
                    retried.append(i)
                    await asyncio.sleep(random.uniform(0.1, 1))  # noqa: S311

            return await asyncio.gather(*(one(i) for i in range(CALLS)))

    answers = Counter(asyncio.run(burst()))
    # Personne n'est resté sans réponse, et chaque demande a abouti une fois.
    assert answers == {
        ("GET expenses", 200): CALLS // 4,
        ("GET messages", 200): CALLS // 4,
        ("POST messages", 201): CALLS // 4,
        ("POST expenses", 201): CALLS // 4,
    }, f"{len(retried)} nouveaux essais"
    with app_engine.connect() as c:
        kept = c.execute(
            text(
                "SELECT count(*), count(DISTINCT description) FROM jini.expenses "
                "WHERE description LIKE :m"
            ),
            {"m": f"{mark}%"},
        ).one()
        sent = c.execute(
            text("SELECT count(*) FROM jini.messages WHERE conversation_id = :c AND kind = 'text'"),
            {"c": group.json()["id"]},
        ).scalar_one()
        broken = [r for r in verify_all(c) if not r.ok]
    # Ce qui est annoncé enregistré l'est, une seule fois.
    assert tuple(kept) == (CALLS // 4,) * 2
    assert sent == CALLS // 4
    assert broken == []


def test_the_readings_of_one_person_do_not_wait_for_each_other(
    team: Team, migrator_engine: Engine
) -> None:
    """Une écriture en cours tient la session ; les pages ouvertes à côté se lisent quand même."""
    client, _ = team.as_(team.finance)
    with migrator_engine.connect() as c, c.begin():
        c.execute(text("SET LOCAL lock_timeout = '5s'"))
        c.execute(
            text("SELECT id FROM jini.sessions WHERE user_id = :u FOR UPDATE"),
            {"u": team.user_id(migrator_engine, team.finance)},
        )
        with ThreadPoolExecutor(1) as pool:
            reading = pool.submit(client.get, "/api/expenses")
            try:
                assert reading.result(timeout=10).status_code == 200
            finally:
                c.rollback()


def test_an_idle_session_ends_once_under_simultaneous_readings(
    team: Team, app_engine: Engine
) -> None:
    client, _ = team.as_(team.finance)
    team.clock.now += timedelta(hours=13)
    answers = together(lambda: client.get("/api/expenses").status_code, 6)
    assert answers == [401] * 6
    with app_engine.connect() as c:
        ended = c.execute(
            text(
                "SELECT count(*) FROM jini.sessions WHERE user_id = :u AND end_reason = 'expired'"
            ),
            {"u": team.user_id(app_engine, team.finance)},
        ).scalar_one()
    assert ended == 1


def test_a_whole_office_does_not_share_one_message_limit(
    team: Team, app_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tout un bureau partage la même adresse : la limite d'envoi se compte par personne."""
    monkeypatch.setattr(send_limit, "maximum", 2)
    client, csrf = team.as_(team.finance)
    other = team.user_id(app_engine, team.employee)
    group = client.post("/api/messaging/groups", json={"people": [other]}, headers=csrf)
    path = f"/api/messaging/conversations/{group.json()['id']}/messages"

    def say(sub: str) -> int:
        person, headers = team.as_(sub)
        return int(person.post(path, json={"body": "Bonjour"}, headers=headers).status_code)

    assert [say(team.finance) for _ in range(3)] == [201, 201, 429]
    assert say(team.employee) == 201
