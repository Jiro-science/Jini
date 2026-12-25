"""Failles de l'audit de la messagerie après l'étape F (docs/security/2026-12-23-audit-messagerie-
etape-f.md), devenues tests permanents : G1 à G3, G5 à G7."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from jini.company_settings.models import SettingChange
from jini.identity.roles import Function
from jini.messaging import ownership, service
from jini.messaging.access import act_limit

from .capital_support import Team
from .test_files import store as store
from .test_messaging import PRIVATE_TEXT, Chat
from .test_messaging import chat as chat
from .test_messaging import shares as shares
from .test_messaging_groups import _extend, _shared
from .test_messaging_teams import HIDDEN_NAME, _channel, _create, _end_functions, _member
from .test_partners import _department


def _quiet(team: Team, application: Any, sub: str) -> TestClient:
    """Rend la réponse 500 au lieu de lever l'erreur."""
    client, csrf = team.as_(sub)
    other = TestClient(
        application,
        base_url="https://jini.test",
        follow_redirects=False,
        raise_server_exceptions=False,
    )
    for name, value in client.cookies.items():
        other.cookies.set(name, value, domain="jini.test", path="/")
    other.headers.update(csrf)
    return other


# --- G1 : une personne ne bloque pas l'accueil des autres ---


@pytest.mark.parametrize("until", ["0001-01-01T00:00:00+14:00", "0001-01-01T00:00:00Z"])
def test_an_impossible_mark_stops_nobody(
    chat: Chat, team: Team, application: Any, until: str
) -> None:
    base = "/api/messaging"
    everyone = (team.president, team.finance, team.founder, team.employee, team.associate)
    quiet = {sub: _quiet(team, application, sub) for sub in everyone}
    author = quiet[team.associate]
    assert author.post(f"{base}/activity/read", json={"until": until}).status_code == 200
    soon = (team.clock() + timedelta(days=300)).isoformat()
    status = author.post(f"{base}/status", json={"text": "Absent", "until": soon})
    assert status.status_code == 200
    assert [quiet[sub].get(base).status_code for sub in everyone] == [200] * 5
    assert author.get(f"{base}/activity").status_code == 200


def test_the_base_refuses_an_impossible_mark(chat: Chat, team: Team, app_engine: Engine) -> None:
    with app_engine.begin() as c, pytest.raises(IntegrityError):
        c.execute(
            text(
                "INSERT INTO jini.messaging_preferences (user_id, activity_read_at) "
                "VALUES (:u, '0001-01-01') ON CONFLICT (user_id) DO UPDATE "
                "SET activity_read_at = excluded.activity_read_at"
            ),
            {"u": chat.id(team.employee)},
        )


# --- G2 : une absence ne se relit pas au retour ---


def _former_bodies(chat: Chat, sub: str) -> list[Any]:
    return [
        message["body"]
        for passage in chat.get(sub).json()["former"]
        if passage["name"] == HIDDEN_NAME
        for message in chat.get(sub, f"/former/{passage['id']}").json()["messages"]
    ]


def test_a_new_function_elsewhere_does_not_open_the_absence(
    chat: Chat, team: Team, app_engine: Engine, migrator_engine: Engine, assign: Any
) -> None:
    head = team.founder
    assign(head, function=Function.DEPARTMENT_HEAD)
    _department(migrator_engine, team.employee, head)
    mine = next(t for t in chat.get(head).json()["teams"] if t["kind"] == "department")
    channel = _channel(chat, head, mine["id"], team.employee)
    chat.say(team.employee, channel, "Pendant")
    _end_functions(migrator_engine, team.employee)
    team.clock.advance(seconds=60)
    chat.say(head, channel, "Pendant l'absence")
    assign(team.employee, function=Function.EMPLOYEE, started=timedelta(seconds=0))
    team.clock.advance(seconds=60)
    ownership.settle_all(app_engine, team.clock())
    assert chat.get(team.employee, f"/conversations/{channel}").status_code == 404
    assert _former_bodies(chat, team.employee) == ["Pendant"]


def test_a_blocked_account_removed_from_the_team_reads_nothing_more(
    chat: Chat, team: Team, app_engine: Engine, migrator_engine: Engine
) -> None:
    mine = _create(chat, team.employee, team.finance, team.founder)
    channel = _channel(chat, team.employee, mine["id"], team.finance, team.founder)
    chat.say(team.employee, channel, "Pendant")
    blocked = chat.id(team.finance)

    def status(value: str) -> None:
        with migrator_engine.begin() as c:
            c.execute(
                text("UPDATE jini.users SET status = :v WHERE id = :u"),
                {"v": value, "u": blocked},
            )

    status("disabled")
    try:
        # Bloqué seulement : garde sa place.
        ownership.settle_all(app_engine, team.clock())
        assert blocked in _present(app_engine, channel)
        remove = f"/teams/{mine['id']}/members/remove"
        gone = chat.post(team.employee, remove, {"person_id": blocked})
        assert gone.status_code == 200
        assert blocked not in _present(app_engine, channel)
        team.clock.advance(seconds=60)
        chat.say(team.employee, channel, "Après son retrait")
    finally:
        status("active")
    assert _former_bodies(chat, team.finance) == ["Pendant"]


def _present(engine: Engine, conversation: str) -> set[str]:
    with engine.connect() as c:
        return {
            str(uid)
            for uid in c.scalars(
                text(
                    "SELECT user_id FROM jini.conversation_participants "
                    "WHERE conversation_id = :c AND left_at IS NULL"
                ),
                {"c": conversation},
            )
        }


# --- G3 : l'historique partagé ne va pas plus loin ---


def test_only_the_two_people_open_their_history(chat: Chat, team: Team) -> None:
    direct = chat.direct(team.employee, team.finance)
    chat.say(team.employee, direct, PRIVATE_TEXT)
    group = _extend(chat, team.employee, direct, team.founder, share=True).json()["id"]
    path = f"/conversations/{group}/participants"
    body = {"person_id": chat.id(team.associate), "share_history": True}
    refused = chat.post(team.founder, path, body)
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "messaging_refused"
    assert _shared(chat, team.associate, group).status_code == 404
    # Sans l'historique : permis, et rien ne s'ouvre.
    assert chat.post(team.founder, path, body | {"share_history": False}).status_code == 200
    assert _shared(chat, team.associate, group).status_code == 404
    # L'autre des deux personnes, elle, le peut.
    other = {"person_id": chat.id(team.president), "share_history": True}
    assert chat.post(team.finance, path, other).status_code == 200
    assert _shared(chat, team.president, group).status_code == 200


# --- G5 : corriger, épingler ou voter pendant qu'on répond ---


def test_changing_a_message_and_answering_it_do_not_block_each_other(
    chat: Chat, team: Team, application: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = _create(chat, team.employee, team.finance)
    channel = _channel(chat, team.employee, mine["id"], team.finance)
    root = chat.say(team.employee, channel, "Racine")["id"]
    poll = chat.post(
        team.employee,
        f"/conversations/{channel}/polls",
        {"question": "Oui ?", "options": ["a", "b"]},
    ).json()
    vote = {"option_id": poll["poll"]["options"][0]["id"]}
    author = _quiet(team, application, team.employee)
    reader = _quiet(team, application, team.finance)
    codes: list[int] = []
    for n in range(15):
        for target, action, body in (
            (root, "edit", {"body": f"Correction {n}"}),
            (root, "pin", {"pinned": n % 2 == 0}),
            (poll["id"], "vote", vote),
        ):
            monkeypatch.setattr(act_limit, "_calls", {})
            gate = threading.Barrier(2)

            def change(
                target: str = target,
                action: str = action,
                body: dict[str, Any] = body,
                gate: threading.Barrier = gate,
            ) -> int:
                gate.wait()
                return author.post(
                    f"/api/messaging/messages/{target}/{action}", json=body
                ).status_code

            def reply(target: str = target, gate: threading.Barrier = gate) -> int:
                gate.wait()
                return reader.post(
                    f"/api/messaging/conversations/{channel}/messages",
                    json={"body": "Réponse", "reply_to": target},
                ).status_code

            with ThreadPoolExecutor(2) as pool:
                one, two = pool.submit(change), pool.submit(reply)
                codes += [one.result(), two.result()]
    assert set(codes) <= {200, 201}


# --- G6 : le nombre d'équipes ---


def test_creations_are_bounded_even_after_closing(
    chat: Chat, team: Team, app_engine: Engine
) -> None:
    # Le nombre se règle dans Jini, sans redémarrage.
    by = uuid.UUID(chat.id(team.president))
    with Session(app_engine) as db, db.begin():
        for key, value in (("messaging_teams_created", "2"), ("messaging_channels_created", "1")):
            db.add(
                SettingChange(
                    key=key,
                    value=value,
                    rationale="Essai",
                    changed_by=by,
                    changed_at=team.clock(),
                )
            )
    first = _create(chat, team.employee)
    second = _create(chat, team.employee)
    chat.post(team.employee, f"/teams/{second['id']}/closed", {"closed": True})
    more = {"name": "Encore", "color": "green", "people": []}
    assert chat.post(team.employee, "/teams", more).status_code == 403
    # Chacun sa limite.
    _create(chat, team.finance)
    _channel(chat, team.employee, first["id"])
    again = {"name": "Encore", "private": False}
    assert chat.post(team.employee, f"/teams/{first['id']}/channels", again).status_code == 403


def test_the_teams_of_others_are_not_loaded(chat: Chat, team: Team, app_engine: Engine) -> None:
    foreign = _create(chat, team.employee, team.finance)
    mine = _create(chat, team.founder)
    with Session(app_engine) as db:
        me = service.person(db, uuid.UUID(chat.id(team.founder)), team.clock())
        loaded = {str(tid) for tid in service.teams_of(db, me)}
    assert mine["id"] in loaded and foreign["id"] not in loaded


# --- G7 : fermé veut dire lecture seule ---


def test_a_poll_of_a_closed_team_does_not_change(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.finance)
    sent = chat.say(team.finance, mine["general"], "Avant")
    poll = chat.post(
        team.finance,
        f"/conversations/{mine['general']}/polls",
        {"question": "Oui ?", "options": ["a", "b"]},
    ).json()
    chat.post(team.employee, f"/teams/{mine['id']}/closed", {"closed": True})
    closing = chat.post(team.finance, f"/messages/{poll['id']}/close-poll")
    assert closing.status_code == 403
    # Le canal reste tel qu'il est : ni correction ni suppression (RG-59).
    path = f"/messages/{sent['id']}"
    assert chat.post(team.finance, f"{path}/edit", {"body": "Après"}).status_code == 403
    assert chat.post(team.finance, f"{path}/delete").status_code == 403
    seen = chat.get(team.finance, f"/conversations/{mine['general']}").json()
    assert (seen["can_write"], seen["can_delete"]) == (False, False)
    chat.post(team.employee, f"/teams/{mine['id']}/closed", {"closed": False})
    assert chat.post(team.finance, f"{path}/delete").status_code == 200


# --- Contrôlé sans rien trouver, gardé ---


def test_no_path_tells_a_private_channel_to_its_team(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.finance, team.founder)
    channel = _channel(chat, team.finance, mine["id"])
    sent = chat.say(team.finance, channel, f"@{{{chat.id(team.founder)}}} {PRIVATE_TEXT}")
    poll = chat.post(
        team.finance,
        f"/conversations/{channel}/polls",
        {"question": "Oui ?", "options": ["a", "b"]},
    ).json()
    when = (team.clock() + timedelta(hours=1)).isoformat()
    option = poll["poll"]["options"][0]["id"]
    c, m = f"/conversations/{channel}", f"/messages/{sent['id']}"
    general = f"/conversations/{mine['general']}"
    for sub in (team.founder, team.employee):
        for path, body in (
            (f"{c}/scheduled", {"body": "x", "send_at": when}),
            (f"{c}/typing", None),
            (f"{c}/read", {"seq": 1}),
            (f"{c}/polls", {"question": "x", "options": ["a", "b"]}),
            (f"{m}/remind", {"remind_at": when}),
            (f"{m}/report", {"reason": "curieux"}),
            (f"{m}/pin", {"pinned": True}),
            (f"{m}/forward", {"conversation_id": mine["general"]}),
            (f"{m}/edit", {"body": "x"}),
            (f"{m}/delete", None),
            (f"/messages/{poll['id']}/vote", {"option_id": option}),
            (f"/messages/{poll['id']}/close-poll", None),
            (f"{general}/messages", {"body": "x", "reply_to": sent["id"]}),
        ):
            assert chat.post(sub, path, body).status_code == 404, path
        for path in (f"{c}/files", f"{c}/shared", f"{general}/messages?around={sent['id']}"):
            assert chat.get(sub, path).status_code == 404, path
        assert channel not in chat.get(sub, "/activity").text


def test_an_unknown_team_and_a_foreign_one_answer_alike(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.finance)
    for path, body in (
        ("members", _member(chat, team.founder)),
        ("members/remove", _member(chat, team.founder)),
        ("settings", {"name": "X"}),
        ("closed", {"closed": True}),
        ("channels", {"name": "X"}),
    ):
        one, two = (
            chat.post(team.president, f"/teams/{t}/{path}", body)
            for t in (mine["id"], uuid.uuid4())
        )
        assert one.status_code == two.status_code == 404
        assert one.json() == two.json()
