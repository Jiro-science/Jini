"""Messagerie, étape F2 (#209) : équipes ouvertes à tous et propriétaires, canaux privés dont rien
ne paraît (RG-43), fermeture, mentions de tous, notifications par conversation. Noms inventés."""

import json
import uuid
from datetime import timedelta
from typing import Any

import file_samples as samples
import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from jini.messaging import ownership, push, service
from jini.messaging.models import Message
from jini.messaging.realtime import RESYNC, Hub

from .capital_support import Team, _code, together
from .test_files import store as store
from .test_messaging import PRIVATE_TEXT, Chat
from .test_messaging import chat as chat
from .test_messaging import shares as shares

HIDDEN_NAME = "Recrutement-7731"


def _create(chat: Chat, sub: str, *people: str, name: str = "Lancement") -> dict[str, Any]:
    """L'équipe telle que son créateur la voit, avec son canal Général."""
    body = {"name": name, "people": [chat.id(p) for p in people]}
    response = chat.post(sub, "/teams", body)
    assert response.status_code == 201, response.text
    general = response.json()["id"]
    team_id = chat.line(sub, general)["team_id"]
    return {**_team(chat, sub, team_id), "general": general}


def _team(chat: Chat, sub: str, team_id: str) -> dict[str, Any]:
    found: dict[str, Any] = next(t for t in chat.get(sub).json()["teams"] if t["id"] == team_id)
    return found


def _teams_of(chat: Chat, sub: str) -> set[str]:
    return {t["id"] for t in chat.get(sub).json()["teams"]}


def _channel(
    chat: Chat, sub: str, team_id: str, *people: str, private: bool = True, name: str = HIDDEN_NAME
) -> str:
    body = {"name": name, "private": private, "people": [chat.id(p) for p in people]}
    response = chat.post(sub, f"/teams/{team_id}/channels", body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _member(chat: Chat, sub: str) -> dict[str, str]:
    return {"person_id": chat.id(sub)}


def _owner(chat: Chat, sub: str, owner: bool = True) -> dict[str, Any]:
    return {"person_id": chat.id(sub), "owner": owner}


def _end_functions(engine: Engine, sub: str) -> None:
    with engine.begin() as c:
        c.execute(
            text(
                "UPDATE jini.function_assignments SET ended_at = now() WHERE user_id = "
                "(SELECT id FROM jini.users WHERE idp_subject = :s)"
            ),
            {"s": sub},
        )


def _actions(engine: Engine, target: str) -> list[str]:
    with engine.connect() as c:
        return list(
            c.scalars(
                text(
                    "SELECT action FROM jini.audit_events WHERE resource_id = :r ORDER BY sequence"
                ),
                {"r": target},
            )
        )


def _rings(chat: Chat, team: Team, message_id: str) -> set[str]:
    with Session(chat.engine) as db:
        row = db.get_one(Message, uuid.UUID(message_id))
        return {str(uid) for uid in push.recipients(db, row, team.clock())}


# --- Équipe commune et propriétaires ---


def test_anyone_inside_creates_a_team_and_owns_it(chat: Chat, team: Team) -> None:
    refusal = chat.post(team.associate, "/teams", {"name": "Associés"})
    assert _code(refusal) == "messaging_refused"
    mine = _create(chat, team.employee, team.finance, team.associate)
    assert mine["owner"] and mine["can_manage"] and not mine["can_leave"]
    assert mine["owners"] == [chat.id(team.employee)]
    # L'associé extérieur voit cette équipe, et aucune autre.
    assert _teams_of(chat, team.associate) == {mine["id"]}
    chat.say(team.associate, mine["general"], "Merci de l'invitation")
    path = f"/teams/{mine['id']}"
    assert _code(chat.post(team.employee, f"{path}/owners", _owner(chat, team.associate))) == (
        "messaging_refused"
    )
    channel = {"name": "Idées"}
    assert _code(chat.post(team.associate, f"{path}/channels", channel)) == "messaging_refused"
    assert _code(chat.get(team.associate, f"{path}/channels")) == "messaging_refused"
    # Un membre crée un canal ; il ne gère pas l'équipe.
    assert chat.post(team.finance, f"{path}/channels", channel).status_code == 201
    for route, body in (
        ("members", _member(chat, team.founder)),
        ("members/remove", _member(chat, team.associate)),
        ("owners", _owner(chat, team.finance)),
        ("settings", {"name": "Autre"}),
        ("logo", {"file_id": None}),
        ("closed", {"closed": True}),
    ):
        assert _code(chat.post(team.finance, f"{path}/{route}", body)) == "messaging_refused"
        # La direction n'y a aucun droit de plus : elle n'est pas membre.
        assert _code(chat.post(team.president, f"{path}/{route}", body)) == "team_not_found"
    assert _code(chat.get(team.president, f"{path}/channels")) == "team_not_found"


def test_owners_manage_and_the_last_one_stays(
    chat: Chat, team: Team, migrator_engine: Engine
) -> None:
    mine = _create(chat, team.employee, team.finance)
    path = f"/teams/{mine['id']}"
    me = _member(chat, team.employee)
    assert _code(chat.post(team.employee, f"{path}/members/remove", me)) == "messaging_refused"
    stepping_down = chat.post(team.employee, f"{path}/owners", _owner(chat, team.employee, False))
    assert _code(stepping_down) == "messaging_refused"
    assert _code(chat.post(team.employee, f"{path}/owners", _owner(chat, team.founder))) == (
        "member_not_found"
    )
    assert chat.post(team.employee, f"{path}/owners", _owner(chat, team.finance)).status_code == 200
    settings = {"name": "Libreville", "color": "teal", "members_create": False}
    assert chat.post(team.finance, f"{path}/settings", settings).status_code == 200
    assert chat.post(team.employee, f"{path}/members/remove", me).status_code == 200
    assert mine["id"] not in _teams_of(chat, team.employee)
    after = _team(chat, team.finance, mine["id"])
    assert (after["name"], after["color"], after["owners"]) == (
        "Libreville",
        "teal",
        [chat.id(team.finance)],
    )
    chat.post(team.finance, f"{path}/members", _member(chat, team.founder))
    refusal = chat.post(team.founder, f"{path}/channels", {"name": "Affiches"})
    assert _code(refusal) == "messaging_refused"
    assert _actions(migrator_engine, mine["id"]) == [
        "message_team.created",
        "message_team.owner_added",
        "message_team.settings_changed",
        "message_team.member_removed",
        "message_team.member_added",
    ]


def test_the_president_takes_over_a_team_without_owner(
    chat: Chat, team: Team, app_engine: Engine, migrator_engine: Engine
) -> None:
    mine = _create(chat, team.employee, team.finance)
    ownership.settle_all(app_engine, team.clock())
    assert mine["id"] not in _teams_of(chat, team.president)
    _end_functions(migrator_engine, team.employee)
    team.clock.advance(seconds=5)
    ownership.settle_all(app_engine, team.clock())
    ownership.settle_all(app_engine, team.clock())
    assert _team(chat, team.president, mine["id"])["can_manage"]
    assert _actions(migrator_engine, mine["id"]).count("message_team.owner_assigned") == 1


def test_teams_made_by_jini_are_not_managed_by_hand(chat: Chat, team: Team) -> None:
    company = next(t for t in chat.get(team.president).json()["teams"] if t["kind"] == "company")
    assert company["owner"] and not company["can_manage"] and not company["can_leave"]
    path = f"/teams/{company['id']}"
    for route, body in (
        ("members", _member(chat, team.associate)),
        ("members/remove", _member(chat, team.employee)),
        ("members/remove", _member(chat, team.president)),
        ("owners", _owner(chat, team.employee)),
        ("settings", {"name": "Autre"}),
        ("closed", {"closed": True}),
        ("channels", {"name": "Bis"}),
    ):
        assert _code(chat.post(team.president, f"{path}/{route}", body)) == "messaging_refused"


# --- Canal privé ---


def test_typing_is_told_everywhere_unless_turned_off(
    chat: Chat, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = _create(chat, team.finance)
    channel = _channel(chat, team.finance, mine["id"], private=False)
    group = chat.group(team.finance, team.founder)
    direct = chat.direct(team.finance, team.founder)
    told: list[str] = []
    monkeypatch.setattr(
        service, "announce", lambda _db, kind, conversation, **_: told.append(str(conversation))
    )
    for conversation in (channel, group, direct):
        answer = chat.post(team.finance, f"/conversations/{conversation}/typing")
        assert answer.status_code == 200, answer.text
    assert told == [channel, group, direct]
    chat.post(team.finance, "/preferences", {"show_typing": False})
    assert chat.post(team.finance, f"/conversations/{channel}/typing").status_code == 200
    assert told == [channel, group, direct]


def test_nothing_of_a_private_channel_appears_to_others(
    chat: Chat, team: Team, app_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = _create(chat, team.employee, team.finance, team.founder, team.associate)
    channel = _channel(chat, team.finance, mine["id"], team.founder)
    attached = chat.attach(team.finance, "candidats.pdf", samples.PDF).json()["id"]
    call = f"@{{channel}} @{{{chat.id(team.employee)}}} {PRIVATE_TEXT}"
    sent = chat.say(team.finance, channel, call, attachments=[attached])
    reply = chat.say(team.founder, channel, "Vu", reply_to=sent["id"])
    unknown = str(uuid.uuid4())

    # Propriétaire de l'équipe, membre, Président : ni nom, ni existence, ni compteur.
    for sub in (team.employee, team.associate, team.president):
        view = chat.get(sub).text
        assert channel not in view and HIDDEN_NAME not in view
        assert chat.get(sub, "/unread").json() == {"conversations": 0}
        assert chat.post(sub, "/search", {"query": "mangue"}).json()["hits"] == []
        assert chat.get(sub, f"/attachments/{attached}").status_code == 404
        body = {"body": "Bonjour"}
        for method, path, data in (
            ("get", "/conversations/{c}", None),
            ("get", "/conversations/{c}/messages", None),
            ("post", "/conversations/{c}/messages", body),
            ("post", "/conversations/{c}/state", {"notify": "all"}),
            ("post", "/conversations/{c}/participants/remove", _member(chat, sub)),
            ("post", "/conversations/{c}/owners", _owner(chat, sub)),
        ):
            answers = []
            for target in (channel, unknown):
                where = path.format(c=target)
                answers.append(
                    chat.get(sub, where) if method == "get" else chat.post(sub, where, data)
                )
            # La même réponse que pour une conversation qui n'existe pas.
            assert [a.status_code for a in answers] == [404, 404], path
            assert answers[0].json() == answers[1].json()
        for message in (sent["id"], reply["id"]):
            assert chat.post(sub, f"/messages/{message}/save", {"saved": True}).status_code == 404
    for sub in (team.associate, team.president):
        closing = [
            chat.post(sub, f"/conversations/{c}/closed", {"closed": True})
            for c in (channel, unknown)
        ]
        assert [c.status_code for c in closing] == [404, 404]
        assert closing[0].json() == closing[1].json()

    # Ni notification, ni événement : une mention n'y change rien.
    members = {chat.id(team.finance), chat.id(team.founder)}
    assert _rings(chat, team, sent["id"]) == {chat.id(team.founder)}
    with Session(app_engine) as db:
        readers = service.readers(db, uuid.UUID(channel), team.clock())
        assert {str(uid) for uid in readers} == members
    hub = Hub(app_engine, team.clock)
    everyone = frozenset(
        uuid.UUID(chat.id(s))
        for s in (team.employee, team.finance, team.founder, team.associate, team.president)
    )
    told: list[tuple[set[str], str]] = []
    monkeypatch.setattr(hub, "online", lambda: everyone)
    monkeypatch.setattr(
        hub, "_send", lambda who, event: told.append(({str(u) for u in who}, event))
    )
    hub.deliver(json.dumps({"kind": "message", "conversation": channel, "by": unknown}))
    assert [who for who, _ in told] == [members]


def test_the_team_owner_sees_the_name_and_closes_without_reading(
    chat: Chat, team: Team, migrator_engine: Engine
) -> None:
    mine = _create(chat, team.employee, team.finance, team.founder)
    channel = _channel(chat, team.finance, mine["id"], team.founder)
    path = f"/teams/{mine['id']}/channels"
    line = next(c for c in chat.get(team.employee, path).json()["channels"] if c["id"] == channel)
    assert line == {
        "id": channel,
        "name": HIDDEN_NAME,
        "general": False,
        "private": True,
        "closed": False,
        "members": 2,
        "owners": [chat.id(team.finance)],
    }
    assert _code(chat.get(team.finance, path)) == "messaging_refused"
    shut = f"/conversations/{channel}/closed"
    assert _code(chat.post(team.founder, shut, {"closed": True})) == "messaging_refused"
    assert chat.post(team.employee, shut, {"closed": True}).status_code == 200
    assert chat.get(team.employee, f"/conversations/{channel}").status_code == 404
    # Ses membres le relisent, sans y écrire ; son propriétaire peut le rouvrir.
    assert chat.line(team.founder, channel)["closed"]
    late = chat.post(team.founder, f"/conversations/{channel}/messages", {"body": "Encore"})
    assert _code(late) == "messaging_refused"
    assert chat.post(team.finance, shut, {"closed": False}).status_code == 200
    chat.say(team.founder, channel, "Encore")
    assert _actions(migrator_engine, channel) == [
        "message_channel.private_created",
        "message_channel.closed",
        "message_channel.reopened",
    ]


def test_a_private_channel_takes_only_members_of_its_team(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.finance)
    body = {"name": HIDDEN_NAME, "private": True, "people": [chat.id(team.president)]}
    path = f"/teams/{mine['id']}/channels"
    assert _code(chat.post(team.employee, path, body)) == "messaging_refused"
    channel = _channel(chat, team.employee, mine["id"])
    invite = f"/conversations/{channel}/participants"
    outside = {**_member(chat, team.president), "share_history": True}
    assert _code(chat.post(team.employee, invite, outside)) == "messaging_refused"
    chat.say(team.employee, channel, "Avant")
    # Un canal montre tout son historique à qui y entre, quoi que dise la demande.
    inside = {**_member(chat, team.finance), "share_history": False}
    assert chat.post(team.employee, invite, inside).status_code == 200
    assert [m["body"] for m in chat.read(team.finance, channel)] == ["Avant"]
    assert _code(chat.post(team.finance, f"{invite}/remove", _member(chat, team.employee))) == (
        "messaging_refused"
    )
    assert _code(chat.post(team.employee, f"/conversations/{channel}/name", {"name": "X"})) == (
        "messaging_refused"
    )


def test_leaving_the_team_closes_its_private_channels(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.finance, team.founder)
    channel = _channel(chat, team.finance, mine["id"], team.founder)
    chat.say(team.finance, channel, "Pendant")
    team.clock.advance(seconds=1)
    leave = f"/teams/{mine['id']}/members/remove"
    assert chat.post(team.employee, leave, _member(chat, team.finance)).status_code == 200
    assert channel not in chat.seen_by(team.finance)
    # Le plus ancien membre restant devient propriétaire.
    assert chat.get(team.founder, f"/conversations/{channel}").json()["owners"] == [
        chat.id(team.founder)
    ]
    chat.say(team.founder, channel, "Après")
    former = next(f for f in chat.get(team.finance).json()["former"] if f["name"] == HIDDEN_NAME)
    page = chat.get(team.finance, f"/former/{former['id']}").json()["messages"]
    assert [m["body"] for m in page] == ["Pendant"]
    # Le dernier membre parti, le canal se ferme.
    chat.post(
        team.founder, f"/conversations/{channel}/participants/remove", _member(chat, team.founder)
    )
    lines = chat.get(team.employee, f"/teams/{mine['id']}/channels").json()["channels"]
    assert next(c for c in lines if c["id"] == channel)["closed"]


def test_losing_the_function_dates_the_departure_before_the_next_message(
    chat: Chat, team: Team, migrator_engine: Engine, assign: Any
) -> None:
    """Canal privé d'une équipe de pôle : on en sort avec le pôle, sans rien relire d'après."""
    from jini.identity.roles import Function

    from .test_partners import _department

    head = team.founder
    assign(head, function=Function.DEPARTMENT_HEAD)
    _department(migrator_engine, team.employee, head)
    mine = next(t for t in chat.get(head).json()["teams"] if t["kind"] == "department")
    refused = {"name": HIDDEN_NAME, "private": True}
    assert _code(chat.post(team.employee, f"/teams/{mine['id']}/channels", refused)) == (
        "messaging_refused"
    )
    channel = _channel(chat, head, mine["id"], team.employee)
    chat.say(team.employee, channel, "Pendant")
    with migrator_engine.begin() as c:
        c.execute(
            text("UPDATE jini.function_assignments SET department_id = NULL WHERE user_id = :u"),
            {"u": chat.id(team.employee)},
        )
    assert chat.get(team.employee, f"/conversations/{channel}").status_code == 404
    chat.say(head, channel, "Après")
    former = next(f for f in chat.get(team.employee).json()["former"] if f["name"] == HIDDEN_NAME)
    page = chat.get(team.employee, f"/former/{former['id']}").json()["messages"]
    assert [m["body"] for m in page] == ["Pendant"]


# --- Fermeture ---


def test_a_closed_team_is_read_only_and_reopens(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.finance)
    general, path = mine["general"], f"/teams/{mine['id']}"
    sent = chat.say(team.finance, general, "Avant")
    assert _code(
        chat.post(team.employee, f"/conversations/{general}/closed", {"closed": True})
    ) == ("messaging_refused")
    assert chat.post(team.employee, f"{path}/closed", {"closed": True}).status_code == 200
    assert (
        _team(chat, team.finance, mine["id"])["closed"]
        and chat.line(team.finance, general)["closed"]
    )
    assert [m["body"] for m in chat.read(team.finance, general)] == ["Avant"]
    for where, body in (
        (f"/conversations/{general}/messages", {"body": "Après"}),
        (f"/messages/{sent['id']}/reaction", {"reaction": "like", "active": True}),
        (f"{path}/channels", {"name": "Bis"}),
    ):
        assert _code(chat.post(team.finance, where, body)) == "messaging_refused"
    assert _code(chat.post(team.employee, f"{path}/members", _member(chat, team.founder))) == (
        "team_closed"
    )
    chat.post(team.employee, f"{path}/closed", {"closed": False})
    chat.say(team.finance, general, "Après")


# --- Mentions de tous et notifications ---


def test_calling_everyone_follows_the_rule_of_the_place(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance, team.founder)
    called = chat.say(team.employee, group, "@{all} réunion à 10 h")
    assert chat.line(team.finance, group)["mentions"] == 1
    assert _rings(chat, team, called["id"]) == {chat.id(team.finance), chat.id(team.founder)}
    company = next(c for c in chat.get(team.employee).json()["conversations"] if c["general"])["id"]
    where = f"/conversations/{company}/messages"
    assert _code(chat.post(team.employee, where, {"body": "@{channel} bonjour"})) == (
        "messaging_refused"
    )
    # Ni par une correction, ni par un envoi prévu.
    plain = chat.say(team.employee, company, "Bonjour")
    edit = {"body": "@{team} bonjour"}
    assert _code(chat.post(team.employee, f"/messages/{plain['id']}/edit", edit)) == (
        "messaging_refused"
    )
    later = {"body": "@{channel}", "send_at": (team.clock() + timedelta(hours=1)).isoformat()}
    assert _code(chat.post(team.employee, f"/conversations/{company}/scheduled", later)) == (
        "messaging_refused"
    )
    everyone = chat.say(team.president, company, "@{channel} bonjour")
    assert chat.id(team.employee) in _rings(chat, team, everyone["id"])
    assert chat.id(team.associate) not in _rings(chat, team, everyone["id"])
    mine = _create(chat, team.employee, team.finance)
    chat.say(team.finance, mine["general"], "@{team} prêts ?")
    chat.post(team.employee, f"/teams/{mine['id']}/settings", {"members_call": False})
    where = f"/conversations/{mine['general']}/messages"
    assert _code(chat.post(team.finance, where, {"body": "@{team}"})) == "messaging_refused"
    assert chat.get(team.finance, f"/conversations/{mine['general']}").json()["calls"] == []


def test_each_person_chooses_what_rings(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.finance)
    general, finance = mine["general"], chat.id(team.finance)
    state = f"/conversations/{general}/state"

    def rings(body: str) -> bool:
        return finance in _rings(chat, team, chat.say(team.employee, general, body)["id"])

    named = f"@{{{finance}}} regarde"
    assert chat.line(team.finance, general)["notify"] == "mentions"
    assert [rings("Rien"), rings("@{channel} tous"), rings(named)] == [False, True, True]
    chat.post(team.finance, state, {"notify": "all"})
    assert rings("Rien")
    chat.post(team.finance, state, {"notify": "none"})
    assert not rings(named)
    # Masqué : ne compte et ne prévient que pour une mention en personne.
    chat.post(team.finance, state, {"notify": "all", "hidden": True})
    seq = chat.read(team.finance, general)[-1]["seq"]
    chat.post(team.finance, f"/conversations/{general}/read", {"seq": seq})
    assert not rings("@{channel} tous")
    assert chat.get(team.finance, "/unread").json() == {"conversations": 0}
    assert rings(named)
    assert chat.get(team.finance, "/unread").json() == {"conversations": 1}
    group = chat.group(team.employee, team.finance)
    refusal = chat.post(team.finance, f"/conversations/{group}/state", {"hidden": True})
    assert _code(refusal) == "not_a_channel"


# --- Logo ---


def test_a_logo_is_checked_and_shown_to_members_only(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.finance)
    path = f"/teams/{mine['id']}/logo"

    def upload(sub: str, name: str, data: bytes) -> str:
        client, csrf = team.as_(sub)
        headers = {**csrf, "X-File-Name": name, "Content-Type": "application/octet-stream"}
        found: str = client.post("/api/files", content=data, headers=headers).json()["id"]
        return found

    assert chat.get(team.finance, path).status_code == 404
    for name, data in (("contrat.pdf", samples.PDF), ("logo.png", samples.PNG)):
        refusal = chat.post(team.employee, path, {"file_id": upload(team.employee, name, data)})
        assert _code(refusal) == "photo_refused"
    # Le fichier d'une autre personne.
    foreign = upload(team.finance, "logo.jpg", samples.JPEG)
    assert chat.post(team.employee, path, {"file_id": foreign}).status_code == 404
    own = upload(team.employee, "logo.jpg", samples.JPEG)
    assert chat.post(team.employee, path, {"file_id": own}).status_code == 200
    assert _team(chat, team.finance, mine["id"])["logo"] == own
    shown = chat.get(team.finance, path)
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/jpeg"
    assert chat.get(team.president, path).status_code == 404
    chat.post(team.employee, path, {"file_id": None})
    assert chat.get(team.finance, path).status_code == 404


# --- Base ---


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE jini.conversations SET kind = 'channel' WHERE id = :c",
        "UPDATE jini.conversations SET team_id = NULL WHERE id = :c",
        "DELETE FROM jini.conversation_participants WHERE conversation_id = :c",
        "UPDATE jini.conversation_participants SET hidden_until = 0 WHERE conversation_id = :c",
    ],
)
def test_the_application_cannot_open_a_private_channel(
    chat: Chat, team: Team, app_engine: Engine, statement: str
) -> None:
    mine = _create(chat, team.employee, team.finance)
    channel = _channel(chat, team.employee, mine["id"])
    with pytest.raises(DBAPIError), app_engine.begin() as c:
        c.execute(text(statement), {"c": channel})


def test_a_removed_member_only_learns_to_reload(
    chat: Chat, team: Team, app_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = Hub(app_engine, team.clock)
    mine = _create(chat, team.employee, team.finance)
    gone = chat.id(team.finance)
    chat.post(team.employee, f"/teams/{mine['id']}/members/remove", _member(chat, team.finance))
    told: list[tuple[set[str], str]] = []
    monkeypatch.setattr(hub, "online", lambda: frozenset({uuid.UUID(gone)}))
    monkeypatch.setattr(
        hub, "_send", lambda who, event: told.append(({str(u) for u in who}, event))
    )
    event = {"kind": "conversation", "conversation": mine["general"], "by": gone, "removed": gone}
    hub.deliver(json.dumps(event))
    assert ({gone}, RESYNC) in told and all(not who or e == RESYNC for who, e in told)


def test_a_channel_name_is_used_once_in_a_team(chat: Chat) -> None:
    team = chat.team
    mine = _create(chat, team.employee, team.finance)
    path = f"/teams/{mine['id']}/channels"
    body = {"name": "Projets", "private": False, "people": []}
    # Quatre créations au même instant : une seule passe.
    sent = together(lambda: chat.post(team.employee, path, body))
    assert sorted(r.status_code for r in sent) == [201, 409, 409, 409]
    assert _code(chat.post(team.employee, path, {**body, "name": " PROJETS "})) == (
        "channel_name_taken"
    )
    # Fermé, il garde son nom : il peut rouvrir.
    channel = next(r for r in sent if r.status_code == 201).json()["id"]
    chat.post(team.employee, f"/conversations/{channel}/closed", {"closed": True})
    assert _code(chat.post(team.employee, path, body)) == "channel_name_taken"
    # Deux équipes peuvent porter le même nom, et chacune a ses canaux.
    twin = _create(chat, team.employee, name="Lancement")
    assert chat.post(team.employee, f"/teams/{twin['id']}/channels", body).status_code == 201


def test_a_hidden_channel_is_not_given_away_by_its_name(chat: Chat) -> None:
    team = chat.team
    mine = _create(chat, team.employee, team.finance)
    _channel(chat, team.employee, mine["id"])
    body = {"name": HIDDEN_NAME, "private": False, "people": []}
    # L'autre membre ne sait pas que ce canal privé existe : rien ne le lui apprend (RG-43).
    path = f"/teams/{mine['id']}/channels"
    assert chat.post(team.finance, path, body).status_code == 201
