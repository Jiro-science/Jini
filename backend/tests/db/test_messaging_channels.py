"""Canaux en discussion simple (ADR-0060, #242) : les anciennes réponses rangées et les anciens
sujets se lisent toujours, plus aucun ne s'écrit. Noms inventés."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text

from jini.config import Settings
from jini.messaging.access import _title_key
from jini.messaging.cipher import Cipher
from jini.retention import purge

from .capital_support import Team, _code
from .test_messaging import Chat
from .test_messaging import chat as chat
from .test_messaging import shares as shares
from .test_messaging_teams import _channel, _create
from .test_vault import store as store

TITLE = "Ouverture du dépôt"


class Old:
    """Messages comme les écrivait la version d'avant."""

    def __init__(self, engine: Engine, settings: Settings) -> None:
        assert settings.message_keys is not None
        self.engine = engine
        self.box = Cipher(settings.message_keys.get_secret_value())

    def reply(self, message: str, root: str) -> None:
        with self.engine.begin() as c:
            c.execute(
                text("UPDATE jini.messages SET thread_id = :r WHERE id = :m"),
                {"r": root, "m": message},
            )

    def title(self, message: str, title: str = TITLE) -> None:
        sealed = self.box.encrypt(title.encode(), _title_key(uuid.UUID(message)))
        with self.engine.begin() as c:
            c.execute(
                text("UPDATE jini.messages SET title = :t WHERE id = :m"),
                {"t": sealed, "m": message},
            )


@pytest.fixture
def old(migrator_engine: Engine, settings: Settings) -> Old:
    return Old(migrator_engine, settings)


@pytest.fixture
def channel(chat: Chat, team: Team) -> str:
    """Canal « Général » d'une équipe de deux personnes."""
    return str(_create(chat, team.employee, team.finance)["general"])


def test_old_replies_take_their_place_and_quote_their_message(
    chat: Chat, team: Team, channel: str, old: Old
) -> None:
    root = chat.say(team.employee, channel, "Qui prend la garde ?")
    other = chat.say(team.employee, channel, "Autre chose")
    reply = chat.say(team.finance, channel, "Moi")
    cites = chat.say(team.employee, channel, "Merci", reply_to=reply["id"])
    old.reply(reply["id"], root["id"])
    old.reply(cites["id"], root["id"])

    shown = chat.read(team.finance, channel)
    assert [m["id"] for m in shown] == [root["id"], other["id"], reply["id"], cites["id"]]
    assert shown[2]["reply_to"]["id"] == root["id"]
    assert shown[2]["reply_to"]["excerpt"] == "Qui prend la garde ?"
    # Une citation dans un ancien fil garde ce qu'elle citait.
    assert shown[3]["reply_to"]["id"] == reply["id"]
    # On y arrive par la recherche, et on peut la citer à son tour.
    path = f"/conversations/{channel}/messages"
    near = chat.get(team.finance, path, params={"around": reply["id"]})
    assert reply["id"] in [m["id"] for m in near.json()["messages"]]
    assert chat.say(team.employee, channel, "Noté", reply_to=reply["id"])["reply_to"]


def test_the_unread_count_covers_the_whole_discussion(
    chat: Chat, team: Team, channel: str, old: Old
) -> None:
    chat.line(team.finance, channel)  # Le compte part de la première ouverture.
    root = chat.say(team.employee, channel, "Qui prend la garde ?")["id"]
    last = chat.say(team.employee, channel, "Personne ?")
    old.reply(last["id"], root)
    assert chat.line(team.finance, channel)["unread"] == 2
    assert chat.line(team.finance, channel)["last"]["excerpt"] == "Personne ?"
    chat.post(team.finance, f"/conversations/{channel}/read", {"seq": last["seq"]})
    assert chat.line(team.finance, channel)["unread"] == 0


def test_an_old_topic_keeps_its_title_wherever_it_is_named(
    chat: Chat, team: Team, channel: str, old: Old
) -> None:
    topic = chat.say(team.employee, channel, "Venez à 8 h")["id"]
    old.title(topic)
    chat.say(team.finance, channel, "Vu", reply_to=topic)
    shown = chat.read(team.finance, channel)
    assert shown[0]["title"] == TITLE
    assert shown[1]["reply_to"]["excerpt"] == f"{TITLE}\u00a0: Venez à 8 h"
    hits = chat.post(team.finance, "/search", {"query": "ouverture du depot"}).json()["hits"]
    assert [(h["message_id"], h["title"]) for h in hits] == [(topic, TITLE)]
    group = chat.group(team.employee, team.finance)
    copy = chat.post(team.employee, f"/messages/{topic}/forward", {"conversation_id": group})
    assert (copy.json()["title"], copy.json()["body"]) == (None, f"{TITLE}\nVenez à 8 h")


def test_nothing_new_is_stored_under_a_message_or_with_a_title(
    chat: Chat, team: Team, channel: str, old: Old
) -> None:
    root = chat.say(team.employee, channel, "Premier")["id"]
    path = f"/conversations/{channel}/messages"
    for more, code in (
        ({"thread_id": root}, "threads_closed"),
        ({"title": TITLE}, "titles_closed"),
        # Un message inconnu ne se distingue pas : rien n'est cherché.
        ({"thread_id": str(uuid.uuid4())}, "threads_closed"),
    ):
        answer = chat.post(team.employee, path, {"body": "Non", **more})
        assert (answer.status_code, _code(answer)) == (422, code)
    assert len(chat.read(team.employee, channel)) == 1

    def edit(**body: str) -> Any:
        return chat.post(team.employee, f"/messages/{root}/edit", {"body": "Premier", **body})

    assert _code(edit(title=TITLE)) == "titles_closed"
    # Un ancien titre reste, ou se retire ; il ne change plus.
    old.title(root)
    assert (edit().json()["title"], edit(title=TITLE).json()["title"]) == (TITLE, TITLE)
    assert _code(edit(title="Autre")) == "titles_closed"
    assert edit(title="").json()["title"] is None


def test_old_titles_are_erased_with_their_message(
    chat: Chat,
    team: Team,
    channel: str,
    old: Old,
    purge_engine: Engine,
    settings: Settings,
) -> None:
    topic = chat.say(team.employee, channel, "Texte")["id"]
    old.title(topic, "mangue-4471")
    chat.post(team.employee, f"/messages/{topic}/edit", {"body": "Texte", "title": ""})
    old.title(topic, "mangue-4472")
    chat.post(team.employee, f"/messages/{topic}/delete")
    shown = chat.read(team.finance, channel)[0]
    assert (shown["title"], shown["body"]) == (None, None)
    assert not chat.post(team.finance, "/search", {"query": "mangue"}).json()["hits"]
    purge(purge_engine, settings, team.clock.now + timedelta(days=31))
    with old.engine.connect() as c:
        statement = (
            "SELECT title FROM jini.messages WHERE id = :m UNION ALL "
            "SELECT title FROM jini.message_versions WHERE message_id = :m"
        )
        assert list(c.execute(text(statement), {"m": topic}).scalars()) == [None, None]


def test_a_title_does_not_decrypt_in_place_of_a_text(
    chat: Chat, team: Team, channel: str, old: Old
) -> None:
    topic = chat.say(team.employee, channel, "Texte")["id"]
    old.title(topic)
    with old.engine.begin() as c:
        c.execute(
            text("UPDATE jini.messages SET body = title, title = body WHERE id = :m"), {"m": topic}
        )
    shown = chat.read(team.finance, channel)[0]
    assert (shown["title"], shown["body"]) == (None, None)


def test_a_report_shows_the_titles_as_they_were(
    chat: Chat, team: Team, channel: str, old: Old
) -> None:
    topic = chat.say(team.employee, channel, "Texte")["id"]
    old.title(topic, "Titre d'avant")
    team.clock.now += timedelta(minutes=1)
    chat.post(team.employee, f"/messages/{topic}/edit", {"body": "Texte", "title": ""})
    team.clock.now += timedelta(minutes=1)
    sent = chat.post(team.finance, f"/messages/{topic}/report", {"reason": "À voir"})
    assert sent.json()["handled"] is True, _code(sent)
    report = chat.get(team.president, "/reports").json()["reports"][0]["id"]
    seen = chat.get(team.president, f"/reports/{report}").json()["messages"][0]
    assert seen["title"] is None
    assert [r["title"] for r in seen["replaced"]] == ["Titre d'avant"]


def test_an_old_reply_follows_the_readers_of_its_private_channel(
    chat: Chat, team: Team, old: Old
) -> None:
    mine = _create(chat, team.employee, team.finance, team.president)
    private = _channel(chat, team.employee, mine["id"], team.finance)
    topic = chat.say(team.employee, private, "Texte")["id"]
    old.title(topic, "mangue-4471")
    reply = chat.say(team.finance, private, "mangue lue")["id"]
    old.reply(reply, topic)
    # Membre de l'équipe, pas du canal ; puis hors de l'équipe.
    for sub in (team.president, team.founder):
        path = f"/conversations/{private}/messages"
        for where in ({}, {"around": reply}):
            assert chat.get(sub, path, params=where).status_code == 404
        assert chat.post(sub, "/search", {"query": "mangue"}).json()["hits"] == []
        assert "mangue" not in chat.get(sub, "/activity").text + chat.get(sub).text
