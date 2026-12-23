"""Messagerie, étape C (#193) : fils de discussion d'un canal et sondage rapide. Noms inventés."""

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from jini.config import Settings
from jini.messaging import push
from jini.messaging.models import Message
from jini.messaging.realtime import Hub
from jini.retention import purge

from .capital_support import Team, _code
from .test_expenses import Office
from .test_expenses import office as office
from .test_messaging import Chat, _next
from .test_messaging import chat as chat
from .test_messaging import hub as hub
from .test_messaging import shares as shares
from .test_messaging_comfort import _general, _profiles
from .test_messaging_teams import _create
from .test_vault import store as store

POLL = {"question": "Quel jour pour la réunion ?", "options": ["Lundi", "Mardi"]}


def _thread(chat: Chat, sub: str, conversation: str, root: str) -> list[dict[str, Any]]:
    path = f"/conversations/{conversation}/messages"
    response = chat.get(sub, path, params={"thread": root})
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()["messages"]
    return found


def _shown(chat: Chat, sub: str, conversation: str, message: str) -> dict[str, Any]:
    return next(m for m in chat.read(sub, conversation) if m["id"] == message)


def _found(chat: Chat, sub: str, query: str) -> list[dict[str, Any]]:
    response = chat.post(sub, "/search", {"query": query})
    assert response.status_code == 200, response.text
    hits: list[dict[str, Any]] = response.json()["hits"]
    return hits


def _refusal(response: Any) -> tuple[int, str]:
    return response.status_code, _code(response)


# --- Fils ---


def test_a_thread_stays_out_of_its_channel(chat: Chat, team: Team) -> None:
    general = _general(chat, team.employee)
    root = chat.say(team.employee, general, "Point sur les véhicules")["id"]
    reply = chat.say(team.finance, general, "Deux sont au garage", thread_id=root)
    assert reply["thread_id"] == root
    assert [m["id"] for m in chat.read(team.president, general)][-1] == root
    assert _shown(chat, team.president, general, root)["thread"]["replies"] == 1
    assert [m["id"] for m in _thread(chat, team.president, general, root)] == [root, reply["id"]]
    # La liste montre le dernier message du canal, pas la réponse.
    assert chat.line(team.president, general)["last"]["excerpt"] == "Point sur les véhicules"
    # Une réponse supprimée ne compte plus.
    chat.post(team.finance, f"/messages/{reply['id']}/delete")
    assert _shown(chat, team.president, general, root)["thread"] is None


def test_threads_exist_only_in_channels_and_at_one_level(chat: Chat, team: Team) -> None:
    general = _general(chat, team.employee)
    group = chat.group(team.employee, team.finance)
    inside = chat.say(team.employee, group, "Dans le groupe")["id"]
    path = f"/conversations/{group}/messages"
    refused = chat.post(team.employee, path, {"body": "Non", "thread_id": inside})
    assert refused.status_code == 403
    assert chat.get(team.employee, path, params={"thread": inside}).status_code == 403

    root = chat.say(team.employee, general, "Premier")["id"]
    reply = chat.say(team.employee, general, "Réponse", thread_id=root)["id"]
    other = chat.say(team.employee, general, "Autre sujet")["id"]
    path = f"/conversations/{general}/messages"
    for body in (
        {"body": "Fil dans un fil", "thread_id": reply},
        {"body": "Fil d'une autre conversation", "thread_id": inside},
        {"body": "Cite un autre sujet", "thread_id": root, "reply_to": other},
        {"body": "Cite un fil depuis le canal", "reply_to": reply},
    ):
        assert _refusal(chat.post(team.employee, path, body)) == (404, "message_not_found"), body


def test_a_thread_has_exactly_the_readers_of_its_channel(
    chat: Chat, office: Office, migrator_engine: Engine
) -> None:
    team = office.team
    lines = chat.get(office.head).json()
    mine = next(t["id"] for t in lines["teams"] if t["kind"] == "department")
    channel = next(c["id"] for c in lines["conversations"] if c["team_id"] == mine)
    root = chat.say(office.head, channel, "Planning de l'équipe")["id"]
    reply = chat.say(team.employee, channel, "Reçu", thread_id=root)["id"]

    def closed(sub: str) -> None:
        path = f"/conversations/{channel}"
        assert chat.get(sub, f"{path}/messages", params={"thread": root}).status_code == 404
        body = {"body": "Coucou", "thread_id": root}
        assert chat.post(sub, f"{path}/messages", body).status_code == 404
        assert chat.post(sub, f"{path}/read", {"seq": 1, "thread_id": root}).status_code == 404
        assert chat.post(sub, f"/messages/{reply}/save", {"saved": True}).status_code == 404
        assert not _found(chat, sub, "Reçu")

    closed(office.other)
    assert _found(chat, team.employee, "Reçu")
    # Il quitte le pôle : le fil auquel il participait se ferme avec le canal.
    assert len(_thread(chat, team.employee, channel, root)) == 2
    with migrator_engine.begin() as c:
        c.execute(
            text("UPDATE jini.function_assignments SET department_id = :d WHERE user_id = :u"),
            {"d": office.tech, "u": chat.id(team.employee)},
        )
    closed(team.employee)


def test_unread_replies_count_for_those_who_follow(chat: Chat, team: Team) -> None:
    general = _general(chat, team.employee)
    root = chat.say(team.employee, general, "Qui prend la navette ?")["id"]
    for sub in (team.finance, team.president):
        last = chat.read(sub, general)[-1]["seq"]
        chat.post(sub, f"/conversations/{general}/read", {"seq": last})
    reply = chat.say(team.finance, general, "Moi", thread_id=root)

    line = chat.line(team.employee, general)
    assert (line["unread"], line["threads_unread"]) == (0, 1)
    assert _shown(chat, team.employee, general, root)["thread"]["unread"] == 1
    # Le Président ne suit pas ce fil : rien ne lui est signalé, mais il peut le lire.
    line = chat.line(team.president, general)
    assert (line["unread"], line["threads_unread"], line["mentions"]) == (0, 0, 0)
    # Mentionné, il le suit.
    call = f"@{{{chat.id(team.president)}}} et vous ?"
    chat.say(team.finance, general, call, thread_id=root)
    line = chat.line(team.president, general)
    assert (line["threads_unread"], line["mentions"]) == (1, 1)
    followed = chat.get(team.president, f"/conversations/{general}").json()["threads"]
    assert [m["id"] for m in followed] == [root]

    # Lire le canal ne lit pas le fil ; la lecture d'un fil ne recule pas.
    path = f"/conversations/{general}/read"
    chat.post(team.employee, path, {"seq": 10**9})
    assert chat.line(team.employee, general)["threads_unread"] == 1
    last = _thread(chat, team.employee, general, root)[-1]["seq"]
    chat.post(team.employee, path, {"seq": last, "thread_id": root})
    chat.post(team.employee, path, {"seq": reply["seq"], "thread_id": root})
    assert chat.line(team.employee, general)["threads_unread"] == 0
    # Un numéro inventé ne cache pas les réponses à venir.
    chat.post(team.employee, path, {"seq": 10**9, "thread_id": root})
    chat.say(team.finance, general, "Départ à 8 h", thread_id=root)
    assert chat.line(team.employee, general)["threads_unread"] == 1


def test_a_reply_notifies_those_who_follow(chat: Chat, team: Team, app_engine: Engine) -> None:
    general = _general(chat, team.employee)
    root = chat.say(team.employee, general, "Livraison")["id"]

    def called(message: str) -> set[uuid.UUID]:
        with Session(app_engine) as db:
            row = db.get(Message, uuid.UUID(message))
            assert row is not None
            return push.recipients(db, row, team.clock.now)

    employee, finance = uuid.UUID(chat.id(team.employee)), uuid.UUID(chat.id(team.finance))
    first = chat.say(team.finance, general, "En route", thread_id=root)["id"]
    assert called(first) == {employee}
    second = chat.say(team.president, general, "Merci", thread_id=root)["id"]
    assert called(second) == {employee, finance}
    chat.post(team.finance, f"/conversations/{general}/state", {"notify": "none"})
    assert called(second) == {employee}


def test_search_finds_a_reply_and_says_where(chat: Chat, team: Team) -> None:
    general = _general(chat, team.employee)
    root = chat.say(team.employee, general, "Sujet")["id"]
    reply = chat.say(team.finance, general, "Le garagiste rappelle", thread_id=root)["id"]
    hits = [h for h in _found(chat, team.president, "garagiste") if h["message_id"] == reply]
    assert [h["thread_id"] for h in hits] == [root]


def test_the_live_event_names_the_thread(chat: Chat, team: Team, hub: Hub) -> None:
    general = _general(chat, team.employee)
    root = chat.say(team.employee, general, "Sujet")["id"]

    async def scenario() -> None:
        stream = hub.open(uuid.UUID(chat.id(team.president)), asyncio.get_running_loop())
        await asyncio.sleep(1)
        await asyncio.to_thread(chat.say, team.finance, general, "Suite", thread_id=root)
        event = await _next(stream)
        assert (event["kind"], event["thread"]) == ("message", root)
        assert "Suite" not in str(event)

    asyncio.run(scenario())


# --- Sondage ---


def _ask(chat: Chat, sub: str, conversation: str, **changes: Any) -> dict[str, Any]:
    response = chat.post(sub, f"/conversations/{conversation}/polls", {**POLL, **changes})
    assert response.status_code == 201, response.text
    found: dict[str, Any] = response.json()
    return found


def _answers(message: dict[str, Any]) -> list[list[str]]:
    return [o["people"] for o in message["poll"]["options"]]


def test_one_answer_per_person_until_the_author_closes(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance, team.president)
    poll = _ask(chat, team.employee, group)
    assert (poll["body"], [o["label"] for o in poll["poll"]["options"]]) == (
        POLL["question"],
        POLL["options"],
    )
    monday, tuesday = (o["id"] for o in poll["poll"]["options"])
    vote, close = f"/messages/{poll['id']}/vote", f"/messages/{poll['id']}/close-poll"
    finance = chat.id(team.finance)
    assert _answers(chat.post(team.finance, vote, {"option_id": monday}).json()) == [[finance], []]
    assert _answers(chat.post(team.finance, vote, {"option_id": tuesday}).json()) == [[], [finance]]
    # Chaque participant voit qui a répondu quoi.
    assert _answers(_shown(chat, team.president, group, poll["id"])) == [[], [finance]]

    # Ni la direction, ni un autre participant ne clôt à la place de l'auteur.
    assert chat.post(team.president, close).status_code == 403
    assert chat.post(team.employee, close).json()["poll"]["closed_at"] is not None
    late = chat.post(team.president, vote, {"option_id": monday})
    assert _refusal(late) == (409, "poll_closed")
    assert _refusal(chat.post(team.employee, close)) == (409, "poll_closed")
    assert _answers(_shown(chat, team.finance, group, poll["id"])) == [[], [finance]]


def test_an_answer_can_be_withdrawn(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    poll = _ask(chat, team.employee, group)
    monday = poll["poll"]["options"][0]["id"]
    vote = f"/messages/{poll['id']}/vote"
    # Rien à retirer : sans effet. Un corps vide n'est pas un retrait.
    assert _answers(chat.post(team.finance, vote, {"option_id": None}).json()) == [[], []]
    assert chat.post(team.finance, vote, {}).status_code == 422
    chat.post(team.finance, vote, {"option_id": monday})
    chat.post(team.employee, vote, {"option_id": monday})
    # On ne retire que la sienne ; l'autre participant le voit.
    withdrawn = chat.post(team.finance, vote, {"option_id": None})
    assert _answers(withdrawn.json()) == [[chat.id(team.employee)], []]
    assert _answers(_shown(chat, team.employee, group, poll["id"])) == [
        [chat.id(team.employee)],
        [],
    ]
    again = chat.post(team.finance, vote, {"option_id": monday})
    assert len(_answers(again.json())[0]) == 2
    assert chat.post(team.president, vote, {"option_id": None}).status_code == 404
    chat.post(team.employee, f"/messages/{poll['id']}/close-poll")
    late = chat.post(team.finance, vote, {"option_id": None})
    assert _refusal(late) == (409, "poll_closed")


def test_only_a_participant_answers(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    poll = _ask(chat, team.employee, group)
    other = _ask(chat, team.employee, group, question="Et l'heure ?", options=["8 h", "9 h"])
    option = poll["poll"]["options"][0]["id"]
    vote = f"/messages/{poll['id']}/vote"
    # Hors de la conversation : même le Président, comme si le sondage n'existait pas.
    assert chat.post(team.president, vote, {"option_id": option}).status_code == 404
    assert chat.post(team.president, f"/messages/{poll['id']}/close-poll").status_code == 404
    assert chat.post(team.president, f"/conversations/{group}/polls", POLL).status_code == 404
    # Le choix d'un autre sondage, ou inconnu.
    for wrong in (other["poll"]["options"][0]["id"], str(uuid.uuid4())):
        response = chat.post(team.finance, vote, {"option_id": wrong})
        assert _refusal(response) == (404, "poll_option_not_found")
    # Retiré du groupe : il ne répond plus.
    chat.post(
        team.employee,
        f"/conversations/{group}/participants/remove",
        {"person_id": chat.id(team.finance)},
    )
    assert chat.post(team.finance, vote, {"option_id": option}).status_code == 404
    # Un message ordinaire n'est pas un sondage.
    plain = chat.say(team.employee, group, "Bonjour")["id"]
    response = chat.post(team.employee, f"/messages/{plain}/vote", {"option_id": option})
    assert _refusal(response) == (404, "poll_not_found")


def test_only_current_readers_count_in_a_poll(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance, team.president)
    poll = _ask(chat, team.employee, group)
    assert poll["poll"]["readers"] == 3
    first = poll["poll"]["options"][0]["id"]
    vote = f"/messages/{poll['id']}/vote"
    for sub in (team.finance, team.president):
        assert chat.post(sub, vote, {"option_id": first}).status_code == 200
    president, finance = chat.id(team.president), chat.id(team.finance)
    shown = _shown(chat, team.employee, group, poll["id"])
    assert set(_answers(shown)[0]) == {president, finance}

    # Une personne partie : ni son nom, ni sa réponse.
    chat.post(team.employee, f"/conversations/{group}/participants/remove", {"person_id": finance})
    shown = _shown(chat, team.employee, group, poll["id"])
    assert (_answers(shown), shown["poll"]["readers"]) == ([[president], []], 2)
    # Un sondage fermé suit la même règle.
    closed = chat.post(team.employee, f"/messages/{poll['id']}/close-poll").json()
    assert (_answers(closed), closed["poll"]["readers"]) == ([[president], []], 2)


def test_simultaneous_answers_leave_one(chat: Chat, team: Team, app_engine: Engine) -> None:
    group = chat.group(team.employee, team.finance)
    poll = _ask(chat, team.employee, group)
    options = [o["id"] for o in poll["poll"]["options"]]
    client, csrf = team.as_(team.finance)

    def answer(index: int) -> int:
        path = f"/api/messaging/messages/{poll['id']}/vote"
        body = {"option_id": options[index % 2]}
        return int(client.post(path, json=body, headers=csrf).status_code)

    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(answer, range(16))) == {200}
    with app_engine.connect() as c:
        count = c.execute(
            text("SELECT count(*) FROM jini.message_poll_votes WHERE message_id = :m"),
            {"m": poll["id"]},
        ).scalar_one()
    assert count == 1
    assert sum(len(p) for p in _answers(_shown(chat, team.employee, group, poll["id"]))) == 1


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"options": ["Lundi", "  lundi "]}, "poll_same_options"),
        ({"options": ["Lundi", "   "]}, "poll_incomplete"),
        ({"question": "   "}, "poll_incomplete"),
        ({"options": ["Seul"]}, None),
        ({"options": [str(i) for i in range(11)]}, None),
    ],
)
def test_a_badly_formed_poll_is_refused(
    chat: Chat, team: Team, changes: dict[str, Any], code: str | None
) -> None:
    group = chat.group(team.employee, team.finance)
    response = chat.post(team.employee, f"/conversations/{group}/polls", {**POLL, **changes})
    assert response.status_code == 422
    if code:
        assert _code(response) == code


def test_the_question_does_not_change_and_stays_in_place(chat: Chat, team: Team) -> None:
    general = _general(chat, team.employee)
    poll = _ask(chat, team.employee, general)["id"]
    edited = chat.post(team.employee, f"/messages/{poll}/edit", {"body": "Autre question"})
    assert _refusal(edited) == (409, "poll_not_editable")
    group = chat.group(team.employee, team.finance)
    sent = chat.post(team.employee, f"/messages/{poll}/forward", {"conversation_id": group})
    assert _refusal(sent) == (409, "poll_not_forwarded")


def test_a_deleted_poll_disappears_then_its_choices_are_erased(
    chat: Chat, team: Team, purge_engine: Engine, migrator_engine: Engine, settings: Settings
) -> None:
    group = chat.group(team.employee, team.finance)
    gone, kept = _ask(chat, team.employee, group), _ask(chat, team.employee, group)
    chat.post(team.employee, f"/messages/{gone['id']}/delete")
    assert _shown(chat, team.finance, group, gone["id"])["poll"] is None
    option = gone["poll"]["options"][0]["id"]
    response = chat.post(team.finance, f"/messages/{gone['id']}/vote", {"option_id": option})
    assert _refusal(response) == (404, "poll_not_found")

    def labels(poll: str) -> int:
        with migrator_engine.connect() as c:
            statement = "SELECT count(label) FROM jini.message_poll_options WHERE message_id = :m"
            return int(c.execute(text(statement), {"m": poll}).scalar_one())

    purge(purge_engine, settings, team.clock.now + timedelta(days=29))
    assert (labels(gone["id"]), labels(kept["id"])) == (2, 2)
    purge(purge_engine, settings, team.clock.now + timedelta(days=31))
    assert (labels(gone["id"]), labels(kept["id"])) == (0, 2)


def test_choices_are_stored_encrypted(chat: Chat, team: Team, migrator_engine: Engine) -> None:
    group = chat.group(team.employee, team.finance)
    poll = _ask(chat, team.employee, group, options=["Akanda", "Owendo"])["id"]
    with migrator_engine.connect() as c:
        statement = "SELECT label FROM jini.message_poll_options WHERE message_id = :m"
        stored = [bytes(v) for v in c.execute(text(statement), {"m": poll}).scalars()]
    assert len(stored) == 2
    assert all(b"Akanda" not in v and b"Owendo" not in v for v in stored)


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM jini.message_poll_votes",
        "UPDATE jini.message_poll_votes SET user_id = user_id",
        "UPDATE jini.message_poll_options SET label = label",
        "UPDATE jini.message_polls SET message_id = message_id",
        "UPDATE jini.messages SET thread_id = NULL",
        "DELETE FROM jini.message_thread_states",
    ],
)
def test_the_application_role_cannot_rewrite_answers(app_engine: Engine, statement: str) -> None:
    with pytest.raises(DBAPIError, match=r"permission denied|droit refus"), app_engine.begin() as c:
        c.execute(text(statement))


def test_a_page_of_a_channel_brings_the_last_replies(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.finance)
    general = mine["general"]
    post = chat.say(team.employee, general, "Une idée ?")
    alone = chat.say(team.employee, general, "Sans réponse")
    said = [
        chat.say(team.finance, general, f"Réponse {n}", thread_id=post["id"])["id"]
        for n in range(5)
    ]
    chat.post(team.finance, f"/messages/{said[4]}/delete")
    page = chat.get(team.employee, f"/conversations/{general}/messages").json()
    assert [m["id"] for m in page["messages"]] == [post["id"], alone["id"]]
    assert [m["id"] for m in page["replies"]] == said[1:4]
    thread = chat.get(team.employee, f"/conversations/{general}/messages?thread={post['id']}")
    assert thread.json()["replies"] == [] and len(thread.json()["messages"]) == 6


def test_everything_is_marked_read_for_oneself_only(chat: Chat, team: Team) -> None:
    general = _general(chat, team.employee)
    root = chat.say(team.finance, general, "Qui prend la garde ?")["id"]
    chat.say(team.employee, general, "Moi", thread_id=root)
    group = chat.group(team.employee, team.finance, team.president)
    chat.say(team.employee, group, "Bonjour")
    direct = chat.direct(team.finance, team.employee)
    chat.post(team.finance, f"/conversations/{direct}/state", {"unread": True})

    def waiting(sub: str) -> int:
        return int(chat.get(sub, "/unread").json()["conversations"])

    before = waiting(team.president)
    assert waiting(team.finance) == 3 and before > 0
    assert chat.post(team.finance, "/read").status_code == 200
    assert waiting(team.finance) == 0
    lines = chat.get(team.finance).json()["conversations"]
    assert not any(c["unread"] or c["threads_unread"] or c["marked_unread"] for c in lines)
    # Les autres gardent leurs non lus, et la suite compte de nouveau.
    assert waiting(team.president) == before
    chat.say(team.employee, group, "Encore")
    assert waiting(team.finance) == 1


def test_the_list_shows_current_functions(chat: Chat, team: Team, migrator_engine: Engine) -> None:
    _profiles(chat, migrator_engine, team.finance, team.founder)
    people = {p["id"]: p for p in chat.get(team.employee).json()["people"]}
    assert people[chat.id(team.finance)]["functions"] == ["finance"]
    assert people[chat.id(team.founder)]["functions"] == []
