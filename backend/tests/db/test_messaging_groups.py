"""Messagerie, étape F0 (#207) : groupe sans nom, et historique d'une conversation à deux partagé
avec un groupe. Noms inventés."""

from typing import Any

import file_samples as samples
import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from .capital_support import Team
from .test_files import store as store
from .test_messaging import PRIVATE_TEXT, Chat
from .test_messaging import chat as chat
from .test_messaging import shares as shares


def _extend(chat: Chat, sub: str, conversation: str, *people: str, share: bool = False) -> Any:
    body = {"people": [chat.id(p) for p in people], "share_history": share}
    return chat.post(sub, f"/conversations/{conversation}/extend", body)


def _shared(chat: Chat, sub: str, group: str, **params: Any) -> Any:
    return chat.get(sub, f"/conversations/{group}/shared", params=params)


def _named(engine: Engine, person: str, given_name: str) -> None:
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name) "
                "VALUES (:id, :name, 'Essai') "
                "ON CONFLICT (user_id) DO UPDATE SET given_name = :name"
            ),
            {"id": person, "name": given_name},
        )


def test_a_group_may_have_no_name(chat: Chat, team: Team, migrator_engine: Engine) -> None:
    for sub, name in (
        (team.employee, "Yannick"),
        (team.finance, "Prisca"),
        (team.president, "Ada"),
    ):
        _named(migrator_engine, chat.id(sub), name)
    people = [chat.id(team.finance), chat.id(team.president)]
    created = chat.post(team.employee, "/groups", {"people": people})
    assert created.status_code == 201, created.text
    group = created.json()["id"]
    mine, theirs = chat.line(team.employee, group), chat.line(team.finance, group)
    # Chacun voit les autres, pas soi.
    assert not mine["named"]
    assert (mine["name"], theirs["name"]) == ("Ada, Prisca", "Ada, Yannick")

    chat.say(team.employee, group, "Bonjour")
    path = f"/conversations/{group}/participants/remove"
    assert chat.post(team.finance, path, {"person_id": chat.id(team.finance)}).status_code == 200
    former = chat.get(team.finance).json()["former"]
    assert [f["name"] for f in former] == [theirs["name"]]

    assert chat.post(team.employee, f"/conversations/{group}/name", {"name": "Akanda"}).is_success
    line = chat.line(team.president, group)
    assert (line["name"], line["named"]) == ("Akanda", True)


def test_extending_opens_a_group_and_leaves_the_conversation_alone(chat: Chat, team: Team) -> None:
    direct = chat.direct(team.employee, team.finance)
    chat.say(team.employee, direct, PRIVATE_TEXT)
    response = _extend(chat, team.employee, direct, team.president)
    assert response.status_code == 201, response.text
    group = response.json()["id"]
    for sub in (team.employee, team.finance, team.president):
        assert chat.get(sub, f"/conversations/{group}").json()["shared"] is None
        assert _shared(chat, sub, group).status_code == 404
        assert chat.read(sub, group) == []
    assert direct not in chat.seen_by(team.president)
    assert [m["body"] for m in chat.read(team.finance, direct)] == [PRIVATE_TEXT]


def test_a_shared_history_is_bounded_and_read_only(
    chat: Chat, team: Team, app_engine: Engine
) -> None:
    direct = chat.direct(team.employee, team.finance)
    file = chat.attach(team.employee, "plan.png", samples.PNG).json()
    first = chat.say(team.employee, direct, PRIVATE_TEXT, attachments=[file["id"]])
    gone = chat.say(team.finance, direct, "à oublier")
    assert chat.post(team.finance, f"/messages/{gone['id']}/delete").is_success

    response = _extend(chat, team.employee, direct, team.president, share=True)
    group = response.json()["id"]
    late = chat.attach(team.employee, "suite.png", samples.PNG).json()
    after = chat.say(team.employee, direct, "Entre nous", attachments=[late["id"]])
    chat.post(team.employee, f"/messages/{first['id']}/edit", {"body": "Corrigé entre nous"})

    # Annoncé à tous, l'autre personne comprise.
    for sub in (team.employee, team.finance, team.president):
        shared = chat.get(sub, f"/conversations/{group}").json()["shared"]
        assert (shared["by"], shared["other"]) == (chat.id(team.employee), chat.id(team.finance))
    page = _shared(chat, team.president, group).json()
    # Ni la suite, ni une correction faite ensuite, ni un message supprimé.
    assert [(m["body"], m["deleted"]) for m in page["messages"]] == [
        (PRIVATE_TEXT, False),
        (None, True),
    ]
    assert chat.get(team.president, f"/attachments/{file['id']}").status_code == 200
    assert chat.get(team.president, f"/attachments/{late['id']}").status_code == 404

    # Lecture seule : aucune autre route n'ouvre ces messages.
    for path, body in (
        (f"/conversations/{direct}/messages", {"body": "?"}),
        (f"/conversations/{group}/messages", {"body": "?", "reply_to": first["id"]}),
        (f"/messages/{first['id']}/reaction", {"reaction": "like", "active": True}),
        (f"/messages/{first['id']}/forward", {"conversation_id": group}),
        (f"/messages/{first['id']}/save", {"saved": True}),
        (f"/messages/{after['id']}/report", {"reason": "Je veux lire"}),
    ):
        assert chat.post(team.president, path, body).status_code in (403, 404), path
    assert chat.post(team.president, "/search", {"query": "mangue"}).json()["hits"] == []

    # Un tiers au groupe ne lit rien, pas même un fondateur.
    assert _shared(chat, team.founder, group).status_code == 404
    assert chat.get(team.founder, f"/attachments/{file['id']}").status_code == 404

    with app_engine.connect() as c:
        actions = c.execute(
            text(
                "SELECT count(*) FROM jini.audit_events "
                "WHERE action = 'message_history.shared' AND resource_id = :group"
            ),
            {"group": group},
        ).scalar_one()
        assert actions == 1
        # Le partage ne se change pas après coup.
        with pytest.raises(DBAPIError):
            c.execute(text("UPDATE jini.conversations SET shared_until = shared_until + 1000"))


def test_a_shared_history_closes_with_the_group(chat: Chat, team: Team) -> None:
    direct = chat.direct(team.employee, team.finance)
    file = chat.attach(team.employee, "plan.png", samples.PNG).json()
    chat.say(team.employee, direct, PRIVATE_TEXT, attachments=[file["id"]])
    group = _extend(chat, team.employee, direct, team.president, share=True).json()["id"]

    # Arrivé sans l'historique, alors que rien n'est encore écrit dans le groupe.
    people = f"/conversations/{group}/participants"
    body = {"person_id": chat.id(team.founder), "share_history": False}
    assert chat.post(team.employee, people, body).is_success
    assert chat.get(team.founder, f"/conversations/{group}").json()["shared"] is None
    assert _shared(chat, team.founder, group).status_code == 404
    assert chat.get(team.founder, f"/attachments/{file['id']}").status_code == 404

    # Parti : la relecture de 30 jours ne porte que sur le groupe.
    left = {"person_id": chat.id(team.president)}
    assert chat.post(team.president, f"{people}/remove", left).is_success
    assert _shared(chat, team.president, group).status_code == 404
    assert chat.get(team.president, f"/attachments/{file['id']}").status_code == 404


def test_who_may_extend(chat: Chat, team: Team) -> None:
    direct = chat.direct(team.employee, team.finance)
    assert _extend(chat, team.founder, direct, team.president, share=True).status_code == 404
    # Personne de nouveau : ni soi, ni l'autre.
    assert _extend(chat, team.employee, direct, team.finance).status_code == 422
    group = chat.group(team.employee, team.finance)
    assert _extend(chat, team.employee, group, team.president).status_code == 403
