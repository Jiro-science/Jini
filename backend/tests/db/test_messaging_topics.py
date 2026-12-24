"""Messagerie, étape F5 (#222) : sujets avec titre et lignes de rappel d'un canal. Noms inventés."""

import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from jini.config import Settings
from jini.messaging import push
from jini.retention import purge

from .capital_support import Team, _code
from .test_messaging import Chat
from .test_messaging import chat as chat
from .test_messaging import shares as shares
from .test_messaging_teams import _channel, _create
from .test_vault import store as store

TITLE = "Ouverture du dépôt"


@pytest.fixture
def channel(chat: Chat, team: Team) -> str:
    """Canal « Général » d'une équipe de deux personnes."""
    return str(_create(chat, team.employee, team.finance)["general"])


def _page(chat: Chat, sub: str, conversation: str, **where: Any) -> Any:
    response = chat.get(sub, f"/conversations/{conversation}/messages", params=where)
    assert response.status_code == 200, response.text
    return response.json()


def _date(engine: Engine, message: str, at: datetime) -> None:
    """Avancer l'horloge fermerait les sessions : c'est le message qui change de date."""
    with engine.begin() as c:
        c.execute(
            text("UPDATE jini.messages SET created_at = :at WHERE id = :m"),
            {"at": at, "m": message},
        )


def _band(chat: Chat, sub: str, conversation: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = chat.get(sub, f"/conversations/{conversation}").json()["topics"]
    return found


def test_a_topic_shows_its_title_wherever_it_is_named(
    chat: Chat, team: Team, channel: str, app_engine: Engine
) -> None:
    topic = chat.say(team.employee, channel, "Venez à 8 h", title=f"  {TITLE}\n")
    assert topic["title"] == TITLE
    reply = chat.say(team.finance, channel, "Je viens", thread_id=topic["id"])
    chat.say(team.finance, channel, "Vu", reply_to=topic["id"])

    page = _page(chat, team.finance, channel)
    shown = page["messages"][0]
    assert (shown["title"], shown["thread"]["people"]) == (TITLE, [chat.id(team.finance)])
    assert page["messages"][1]["reply_to"]["excerpt"] == f"{TITLE} : Venez à 8 h"
    hits = chat.post(team.finance, "/search", {"query": "ouverture du depot"}).json()["hits"]
    assert [(h["message_id"], h["title"], h["excerpt"]) for h in hits] == [
        (topic["id"], TITLE, "Venez à 8 h")
    ]
    told = chat.get(team.employee, "/activity").json()["items"]
    assert {i["title"] for i in told if i["message_id"] == reply["id"]} == {TITLE}
    chat.post(team.finance, f"/messages/{topic['id']}/save", {"saved": True})
    assert chat.get(team.finance, "/saved").json()["messages"][0]["title"] == TITLE


def test_the_list_and_the_notification_start_with_the_title(
    chat: Chat, team: Team, channel: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    previews: list[str] = []
    monkeypatch.setattr(push, "send_message", lambda *_, **kw: previews.append(kw["preview"]))
    topic = chat.say(team.employee, channel, "Venez à 8 h", title=TITLE)["id"]
    assert chat.line(team.finance, channel)["last"]["excerpt"] == f"{TITLE} : Venez à 8 h"
    chat.say(team.finance, channel, "Je viens", thread_id=topic)
    chat.say(team.finance, channel, "Sans titre")
    assert previews == [f"{TITLE} : Venez à 8 h", f"{TITLE} : Je viens", "Sans titre"]


def test_a_title_belongs_to_a_first_message_of_a_channel(
    chat: Chat, team: Team, channel: str
) -> None:
    root = chat.say(team.employee, channel, "Sans titre")
    assert root["title"] is None
    reply = chat.say(team.employee, channel, "Réponse", thread_id=root["id"])["id"]
    group = chat.group(team.employee, team.finance)
    direct = chat.direct(team.employee, team.finance)
    for conversation, more in ((group, {}), (direct, {}), (channel, {"thread_id": root["id"]})):
        path = f"/conversations/{conversation}/messages"
        body = {"body": "Non", "title": TITLE, **more}
        assert chat.post(team.employee, path, body).status_code == 403, conversation
    inside = chat.say(team.employee, group, "Dans le groupe")["id"]
    for message in (reply, inside):
        body = {"body": "Non", "title": TITLE}
        assert chat.post(team.employee, f"/messages/{message}/edit", body).status_code == 403
    for title in ("x" * 121, "\u3164", "\u2800\u2800"):
        body = {"body": "Non", "title": title}
        path = f"/conversations/{channel}/messages"
        assert chat.post(team.employee, path, body).status_code == 422
    # Vide, ou fait de blancs ordinaires : pas de titre.
    assert chat.say(team.employee, channel, "Oui", title="  ")["title"] is None


def test_a_title_is_corrected_added_and_removed(chat: Chat, team: Team, channel: str) -> None:
    topic = chat.say(team.employee, channel, "Venez à 8 h", title=TITLE)["id"]

    def edit(sub: str = team.employee, **body: str) -> Any:
        return chat.post(sub, f"/messages/{topic}/edit", {"body": "Venez à 8 h", **body})

    # Une page d'avant cette version n'envoie pas de titre : il reste.
    assert (edit().json()["title"], edit().json()["edited"]) == (TITLE, False)
    changed = edit(title="Dépôt ouvert").json()
    assert (changed["title"], changed["edited"]) == ("Dépôt ouvert", True)
    assert edit(title="").json()["title"] is None
    assert _band(chat, team.employee, channel) == []
    assert edit(title=TITLE).json()["title"] == TITLE
    assert edit(team.finance, title="Le mien").status_code == 403


def test_titles_are_encrypted_then_erased_with_their_message(
    chat: Chat,
    team: Team,
    channel: str,
    purge_engine: Engine,
    migrator_engine: Engine,
    settings: Settings,
) -> None:
    topic = chat.say(team.employee, channel, "Texte", title="mangue-4471")["id"]
    kept = chat.say(team.employee, channel, "Texte", title=TITLE)["id"]
    chat.post(team.employee, f"/messages/{topic}/edit", {"body": "Texte", "title": "mangue-4472"})

    def titles(message: str) -> list[bytes | None]:
        with migrator_engine.connect() as c:
            statement = (
                "SELECT title FROM jini.messages WHERE id = :m UNION ALL "
                "SELECT title FROM jini.message_versions WHERE message_id = :m"
            )
            return list(c.execute(text(statement), {"m": message}).scalars())

    stored = titles(topic)
    assert len(stored) == 2 and all(v and b"mangue" not in bytes(v) for v in stored)

    chat.post(team.employee, f"/messages/{topic}/delete")
    shown = next(m for m in _page(chat, team.finance, channel)["messages"] if m["id"] == topic)
    assert (shown["title"], shown["body"]) == (None, None)
    assert not chat.post(team.finance, "/search", {"query": "mangue"}).json()["hits"]
    assert [t["message_id"] for t in _band(chat, team.finance, channel)] == [kept]
    purge(purge_engine, settings, team.clock.now + timedelta(days=31))
    assert titles(topic) == [None, None]
    assert titles(kept) != [None]


def test_a_title_does_not_decrypt_in_place_of_a_text(
    chat: Chat, team: Team, channel: str, migrator_engine: Engine
) -> None:
    topic = chat.say(team.employee, channel, "Texte", title=TITLE)["id"]
    with migrator_engine.begin() as c:
        c.execute(
            text("UPDATE jini.messages SET body = title, title = body WHERE id = :m"), {"m": topic}
        )
    shown = _page(chat, team.finance, channel)["messages"][0]
    assert (shown["title"], shown["body"]) == (None, None)


def test_the_database_refuses_a_title_on_a_reply(
    chat: Chat, team: Team, channel: str, app_engine: Engine
) -> None:
    root = chat.say(team.employee, channel, "Premier")["id"]
    reply = chat.say(team.employee, channel, "Réponse", thread_id=root)["id"]
    with pytest.raises(DBAPIError, match="title_on_topic"), Session(app_engine) as db:
        db.execute(text("UPDATE jini.messages SET title = 'x' WHERE id = :m"), {"m": reply})


def test_replies_of_one_hour_make_one_notice(
    chat: Chat, team: Team, channel: str, migrator_engine: Engine
) -> None:
    hour = team.clock.now.replace(minute=0, second=0, microsecond=0)
    topic = chat.say(team.employee, channel, "Venez à 8 h", title=TITLE)["id"]
    plain = chat.say(team.employee, channel, "Une idée ?")["id"]
    first = [
        chat.say(team.finance, channel, word, thread_id=topic)["id"] for word in ("Un", "Deux")
    ]
    other = chat.say(team.finance, channel, "Oui", thread_id=plain)["id"]
    last = chat.say(team.employee, channel, "Trois", thread_id=topic)
    later = chat.say(team.finance, channel, "Quatre", thread_id=topic)
    for message, minutes in ((first[0], 1), (first[1], 2), (other, 3), (last["id"], 59)):
        _date(migrator_engine, message, hour + timedelta(minutes=minutes))
    _date(migrator_engine, later["id"], hour + timedelta(minutes=60))

    def lines(sub: str = team.finance) -> list[tuple[Any, ...]]:
        return [
            (n["message_id"], n["replies"], n["title"], n["about"], n["excerpt"])
            for n in _page(chat, sub, channel)["notices"]
        ]

    assert lines() == [
        (other, 1, None, "Une idée ?", "Oui"),
        (last["id"], 3, TITLE, "Venez à 8 h", "Trois"),
        (later["id"], 1, TITLE, "Venez à 8 h", "Quatre"),
    ]
    # Une réponse supprimée ne laisse rien, une question supprimée ne se cite plus.
    chat.post(team.finance, f"/messages/{later['id']}/delete")
    chat.post(team.employee, f"/messages/{plain}/delete")
    assert lines() == [
        (other, 1, None, None, "Oui"),
        (last["id"], 3, TITLE, "Venez à 8 h", "Trois"),
    ]
    assert _page(chat, team.finance, channel, thread=topic)["notices"] == []


def test_each_notice_is_in_one_page_only(
    chat: Chat, team: Team, channel: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jini.messaging import routes

    monkeypatch.setattr(routes, "PAGE", 2)
    roots, expected = [], []
    for n in range(5):
        root = chat.say(team.employee, channel, f"Message {n}")
        roots.append(root)
        expected.append(chat.say(team.finance, channel, f"Oui {n}", thread_id=root["id"])["id"])

    def ids(page: Any) -> list[str]:
        return [n["message_id"] for n in page["notices"]]

    page = _page(chat, team.employee, channel)
    found = ids(page)
    while page["has_older"]:
        page = _page(chat, team.employee, channel, before=page["messages"][0]["seq"])
        found = ids(page) + found
    assert found == expected

    page = _page(chat, team.employee, channel, around=roots[0]["id"])
    found = ids(page)
    while page["has_newer"]:
        page = _page(chat, team.employee, channel, after=page["messages"][-1]["seq"])
        found += ids(page)
    assert found == expected


def test_a_topic_leaves_the_band_after_a_quiet_month(
    chat: Chat, team: Team, channel: str, migrator_engine: Engine
) -> None:
    old = chat.say(team.employee, channel, "Texte", title="Ancien")["id"]
    lively = chat.say(team.employee, channel, "Texte", title="Vivant")["id"]
    chat.say(team.employee, channel, "Sans titre")
    reply = chat.say(team.finance, channel, "Encore là", thread_id=lively)["id"]
    for message in (old, lively):
        _date(migrator_engine, message, team.clock.now - timedelta(days=29))
    band = _band(chat, team.employee, channel)
    assert [(t["message_id"], t["replies"], t["unread"]) for t in band] == [
        (lively, 1, 1),
        (old, 0, 0),
    ]
    # La personne qui a répondu n'a rien à lire.
    assert _band(chat, team.finance, channel)[0]["unread"] == 0
    for message in (old, lively):
        _date(migrator_engine, message, team.clock.now - timedelta(days=31))
    _date(migrator_engine, reply, team.clock.now - timedelta(days=29))
    assert [t["message_id"] for t in _band(chat, team.employee, channel)] == [lively]
    every = chat.get(team.employee, f"/conversations/{channel}/topics").json()
    assert ([t["message_id"] for t in every["topics"]], every["complete"]) == ([lively, old], True)


def test_topics_follow_the_readers_of_a_private_channel(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.finance, team.president)
    private = _channel(chat, team.employee, mine["id"], team.finance)
    topic = chat.say(team.employee, private, "Texte", title="mangue-4471")["id"]
    chat.say(team.finance, private, "Lu", thread_id=topic)

    path = f"/conversations/{private}"
    # Membre de l'équipe, pas du canal ; puis hors de l'équipe.
    for sub in (team.president, team.founder):
        for closed in (path, f"{path}/topics", f"{path}/messages"):
            assert chat.get(sub, closed).status_code == 404
        assert chat.post(sub, "/search", {"query": "mangue"}).json()["hits"] == []
        assert "mangue" not in chat.get(sub, "/activity").text + chat.get(sub).text
    assert _band(chat, team.finance, private)[0]["title"] == "mangue-4471"
    out = {"person_id": chat.id(team.finance)}
    assert chat.post(team.employee, f"{path}/participants/remove", out).status_code == 200
    assert chat.get(team.finance, f"{path}/topics").status_code == 404


def test_only_channels_have_topics(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    assert chat.get(team.employee, f"/conversations/{group}/topics").status_code == 403
    chat.say(team.employee, group, "Bonjour")
    assert _page(chat, team.employee, group)["notices"] == []
    assert _band(chat, team.employee, group) == []


def test_a_forwarded_topic_keeps_its_title(chat: Chat, team: Team, channel: str) -> None:
    topic = chat.say(team.employee, channel, "Venez à 8 h", title=TITLE)["id"]
    elsewhere = str(_create(chat, team.employee, team.finance)["general"])
    group = chat.group(team.employee, team.finance)

    def forward(target: str) -> tuple[Any, Any]:
        sent = chat.post(
            team.employee, f"/messages/{topic}/forward", {"conversation_id": target}
        ).json()
        return sent["title"], sent["body"]

    assert forward(elsewhere) == (TITLE, "Venez à 8 h")
    # Un groupe n'a pas de sujet : le titre devient la première ligne.
    assert forward(group) == (None, f"{TITLE}\nVenez à 8 h")


def test_a_report_shows_the_titles_as_they_were(chat: Chat, team: Team, channel: str) -> None:
    topic = chat.say(team.employee, channel, "Texte", title="Titre d'avant")["id"]
    team.clock.now += timedelta(minutes=1)
    chat.post(team.employee, f"/messages/{topic}/edit", {"body": "Texte", "title": "Titre signalé"})
    team.clock.now += timedelta(minutes=1)
    sent = chat.post(team.finance, f"/messages/{topic}/report", {"reason": "À voir"})
    assert sent.json()["handled"] is True, _code(sent)
    team.clock.now += timedelta(minutes=1)
    chat.post(team.employee, f"/messages/{topic}/edit", {"body": "Texte", "title": "Après"})
    report = chat.get(team.president, "/reports").json()["reports"][0]["id"]
    seen = chat.get(team.president, f"/reports/{uuid.UUID(report)}").json()["messages"][0]
    assert seen["title"] == "Titre signalé"
    assert [r["title"] for r in seen["replaced"]] == ["Titre d'avant"]
