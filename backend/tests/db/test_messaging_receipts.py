"""Coches et « Vu par » (SPEC §6.L, ADR-0063, #247), dans un canal comme en groupe."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from jini.config import Settings
from jini.messaging import service
from jini.retention import purge

from .capital_support import Team
from .test_messaging import Chat
from .test_messaging import chat as chat
from .test_messaging import shares as shares
from .test_messaging_teams import _channel, _create
from .test_vault import store as store


@pytest.fixture
def channel(chat: Chat, team: Team) -> str:
    mine = _create(chat, team.finance, team.employee, team.founder)
    return _channel(chat, team.finance, mine["id"], private=False)


def _ticks(chat: Chat, sub: str, conversation: str) -> tuple[int, int]:
    response = chat.get(sub, f"/conversations/{conversation}/receipts")
    assert response.status_code == 200, response.text
    found = response.json()
    return found["arrived"], found["read"]


def _read(chat: Chat, sub: str, conversation: str, seq: int) -> None:
    response = chat.post(sub, f"/conversations/{conversation}/read", {"seq": seq})
    assert response.status_code == 200, response.text


def _readers(chat: Chat, sub: str, message: str) -> list[dict[str, Any]]:
    response = chat.get(sub, f"/messages/{message}/readers")
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()["readers"]
    return found


def _arrive(app_engine: Engine, chat: Chat, *subs: str) -> None:
    with Session(app_engine) as db, db.begin():
        service.received(db, {uuid.UUID(chat.id(sub)) for sub in subs})


def test_a_channel_message_is_sent_then_arrived_then_read_by_all(
    chat: Chat, team: Team, app_engine: Engine, channel: str
) -> None:
    sent = chat.say(team.finance, channel, "Bonjour à tous")
    seq = sent["seq"]
    assert _ticks(chat, team.finance, channel) == (0, 0)
    _arrive(app_engine, chat, team.employee)
    assert _ticks(chat, team.finance, channel)[0] < seq
    _arrive(app_engine, chat, team.founder)
    assert _ticks(chat, team.finance, channel) == (seq, 0)
    # Lu par une personne : pas encore par tous.
    _read(chat, team.employee, channel, seq)
    assert _ticks(chat, team.finance, channel) == (seq, 0)
    first = team.clock.now
    team.clock.now += timedelta(minutes=5)
    _read(chat, team.founder, channel, seq)
    assert _ticks(chat, team.finance, channel) == (seq, seq)
    readers = _readers(chat, team.finance, sent["id"])
    assert [r["person_id"] for r in readers] == [chat.id(team.employee), chat.id(team.founder)]
    assert readers[0]["read_at"].startswith(first.isoformat()[:19])
    assert readers[0]["read_at"] < readers[1]["read_at"]


def test_discovering_a_channel_is_not_reading_it(chat: Chat, team: Team, channel: str) -> None:
    """La liste commence « tout lu » : la coche ne doit pas le croire."""
    sent = chat.say(team.finance, channel, "Avant votre première visite")
    for sub in (team.employee, team.founder):
        assert chat.get(sub, "").status_code == 200
    assert _ticks(chat, team.finance, channel)[1] == 0
    assert _readers(chat, team.finance, sent["id"]) == []
    for sub in (team.employee, team.founder):
        _read(chat, sub, channel, sent["seq"])
    assert _ticks(chat, team.finance, channel)[1] == sent["seq"]


def test_who_hides_their_reading_is_neither_named_nor_waited_for(
    chat: Chat, team: Team, channel: str
) -> None:
    chat.post(team.founder, "/preferences", {"read_receipts": False})
    sent = chat.say(team.finance, channel, "Bonjour")
    for sub in (team.employee, team.founder):
        _read(chat, sub, channel, sent["seq"])
    only = [chat.id(team.employee)]
    assert [r["person_id"] for r in _readers(chat, team.finance, sent["id"])] == only
    assert _ticks(chat, team.finance, channel)[1] == sent["seq"]
    # « Vu » remis : ce qui a été lu entre-temps ne se dit pas après coup, et rien ne recule.
    chat.post(team.founder, "/preferences", {"read_receipts": True})
    assert [r["person_id"] for r in _readers(chat, team.finance, sent["id"])] == only
    assert _ticks(chat, team.finance, channel)[1] == sent["seq"]
    # Réciproque : qui l'a coupé ne voit rien des autres.
    chat.post(team.finance, "/preferences", {"read_receipts": False})
    assert _readers(chat, team.finance, sent["id"]) == []
    assert _ticks(chat, team.finance, channel)[1] == 0


def test_only_the_author_sees_who_read(chat: Chat, team: Team, channel: str) -> None:
    sent = chat.say(team.finance, channel, "Bonjour")
    assert chat.get(team.employee, f"/messages/{sent['id']}/readers").status_code == 403
    # Hors de l'équipe : la même réponse que pour un message inconnu.
    for path in (f"/messages/{sent['id']}/readers", f"/conversations/{channel}/receipts"):
        assert chat.get(team.associate, path).status_code == 404


def test_a_newcomer_is_not_waited_for_on_older_messages(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    sent = chat.say(team.employee, group, "Avant son arrivée")
    _read(chat, team.finance, group, sent["seq"])
    team.clock.now += timedelta(minutes=1)
    added = chat.post(
        team.employee,
        f"/conversations/{group}/participants",
        {"person_id": chat.id(team.president), "share_history": True},
    )
    assert added.status_code == 200, added.text
    assert _ticks(chat, team.employee, group)[1] == sent["seq"]
    assert [r["person_id"] for r in _readers(chat, team.employee, sent["id"])] == [
        chat.id(team.finance)
    ]


def test_the_reading_time_is_erased_after_30_days(
    chat: Chat, team: Team, purge_engine: Engine, settings: Settings, channel: str
) -> None:
    sent = chat.say(team.finance, channel, "Bonjour")
    _read(chat, team.employee, channel, sent["seq"])
    purge(purge_engine, settings, team.clock.now + timedelta(days=29))
    assert _readers(chat, team.finance, sent["id"])[0]["read_at"] is not None
    purge(purge_engine, settings, team.clock.now + timedelta(days=31))
    assert _readers(chat, team.finance, sent["id"]) == [
        {"person_id": chat.id(team.employee), "read_at": None}
    ]


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM jini.message_reads",
        "UPDATE jini.message_reads SET read_at = now()",
        "UPDATE jini.message_reads SET shown = true",
    ],
)
def test_the_application_cannot_rewrite_a_reading(app_engine: Engine, statement: str) -> None:
    with pytest.raises(DBAPIError), app_engine.begin() as c:
        c.execute(text(statement))


def test_ticks_cost_the_same_for_any_channel_size(chat: Chat, team: Team) -> None:
    small = _create(chat, team.finance, team.employee, name="Petite")["general"]
    people = (team.employee, team.founder, team.president, team.associate)
    large = _create(chat, team.finance, *people, name="Grande")["general"]
    chat.say(team.finance, small, "Bonjour")
    for i in range(12):
        chat.say(team.finance, large, f"Message {i}")

    def cost(conversation: str) -> int:
        asked: list[str] = []

        def note(_c: object, _k: object, statement: str, *_: object) -> None:
            asked.append(statement)

        event.listen(Engine, "before_cursor_execute", note)
        try:
            _ticks(chat, team.finance, conversation)
        finally:
            event.remove(Engine, "before_cursor_execute", note)
        return len(asked)

    cost(small)
    assert cost(large) == cost(small)
