"""Messagerie, étape C (#193) : sondage rapide, et tout marquer comme lu. Noms inventés."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from jini.config import Settings
from jini.retention import purge

from .capital_support import Team, _code
from .test_expenses import office as office
from .test_messaging import Chat
from .test_messaging import chat as chat
from .test_messaging import hub as hub
from .test_messaging import shares as shares
from .test_messaging_comfort import _general, _profiles
from .test_vault import store as store

POLL = {"question": "Quel jour pour la réunion ?", "options": ["Lundi", "Mardi"]}


def _shown(chat: Chat, sub: str, conversation: str, message: str) -> dict[str, Any]:
    return next(m for m in chat.read(sub, conversation) if m["id"] == message)


def _found(chat: Chat, sub: str, query: str) -> list[dict[str, Any]]:
    response = chat.post(sub, "/search", {"query": query})
    assert response.status_code == 200, response.text
    hits: list[dict[str, Any]] = response.json()["hits"]
    return hits


def _refusal(response: Any) -> tuple[int, str]:
    return response.status_code, _code(response)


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


def test_everything_is_marked_read_for_oneself_only(chat: Chat, team: Team) -> None:
    general = _general(chat, team.employee)
    root = chat.say(team.finance, general, "Qui prend la garde ?")["id"]
    chat.say(team.employee, general, "Moi", reply_to=root)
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
    assert not any(c["unread"] or c["marked_unread"] for c in lines)
    # Les autres gardent leurs non lus, et la suite compte de nouveau.
    assert waiting(team.president) == before
    chat.say(team.employee, group, "Encore")
    assert waiting(team.finance) == 1


def test_the_list_shows_current_functions(chat: Chat, team: Team, migrator_engine: Engine) -> None:
    _profiles(chat, migrator_engine, team.finance, team.founder)
    people = {p["id"]: p for p in chat.get(team.employee).json()["people"]}
    assert people[chat.id(team.finance)]["functions"] == ["finance"]
    assert people[chat.id(team.founder)]["functions"] == []
