"""Messagerie, étape E (#195) : envoyer plus tard et « me le rappeler ». Noms inventés."""

import asyncio
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from jini.config import Settings
from jini.messaging import later, push
from jini.messaging.realtime import Hub
from jini.retention import purge

from .capital_support import Team, _code
from .test_expenses import Office
from .test_expenses import office as office
from .test_messaging import Chat, _next
from .test_messaging import chat as chat
from .test_messaging import hub as hub
from .test_messaging import shares as shares
from .test_messaging_comfort import _general
from .test_vault import store as store

SOON = timedelta(minutes=30)


class Later:
    """Les envois prévus d'une équipe de test, et le passage du worker."""

    def __init__(self, chat: Chat, settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
        self.chat, self.settings = chat, settings
        self.personal: list[tuple[str, str, str]] = []
        self.sent: list[str] = []

        def personal(_e: Any, _s: Any, user: uuid.UUID, **shown: Any) -> int:
            self.personal.append((str(user), shown["title"], shown["preview"]))
            return 1

        def message(_e: Any, _s: Any, identifier: uuid.UUID, **_shown: Any) -> int:
            self.sent.append(str(identifier))
            return 1

        monkeypatch.setattr(push, "send_personal", personal)
        monkeypatch.setattr(later.push, "send_message", message)

    @property
    def now(self) -> datetime:
        return self.chat.team.clock.now

    def plan(self, sub: str, conversation: str, body: str, **more: Any) -> Any:
        data = {"body": body, "send_at": (self.now + SOON).isoformat(), **more}
        return self.chat.post(sub, f"/conversations/{conversation}/scheduled", data)

    def remind(self, sub: str, message: str, wait: timedelta | None = SOON) -> Any:
        moment = (self.now + wait).isoformat() if wait is not None else None
        return self.chat.post(sub, f"/messages/{message}/remind", {"remind_at": moment})

    def upcoming(self, sub: str) -> dict[str, Any]:
        response = self.chat.get(sub, "/later")
        assert response.status_code == 200, response.text
        found: dict[str, Any] = response.json()
        return found

    def work(self, after: timedelta = SOON) -> None:
        later.run(self.chat.engine, self.settings, self.now + after)

    def bodies(self, sub: str, conversation: str) -> list[str]:
        return [m["body"] for m in self.chat.read(sub, conversation)]


@pytest.fixture
def plans(chat: Chat, application: Any, monkeypatch: pytest.MonkeyPatch) -> Later:
    return Later(chat, application.state.settings, monkeypatch)


# --- Envoyer plus tard ---


def test_a_planned_message_leaves_once_at_its_time(plans: Later, chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    call = f"@{{{chat.id(team.finance)}}} le rapport est prêt"
    planned = plans.plan(team.employee, group, call, priority="important")
    assert planned.status_code == 201, planned.text
    identifier = planned.json()["id"]

    # Avant l'heure : pour son auteur seul.
    plans.work(SOON - timedelta(minutes=1))
    assert chat.read(team.finance, group) == []
    assert plans.upcoming(team.finance)["scheduled"] == []
    assert [p["body"] for p in plans.upcoming(team.employee)["scheduled"]] == [call]

    plans.work()
    plans.work(SOON + timedelta(minutes=1))
    (message,) = chat.read(team.finance, group)
    assert (message["id"], message["body"], message["priority"]) == (identifier, call, "important")
    assert plans.sent == [identifier]
    assert chat.line(team.finance, group)["mentions"] == 1
    assert chat.line(team.employee, group)["unread"] == 0
    assert plans.upcoming(team.employee)["scheduled"] == []


def test_two_workers_at_once_send_it_once(plans: Later, chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    plans.plan(team.employee, group, "Une seule fois")
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: plans.work(), range(2)))
    assert plans.bodies(team.finance, group) == ["Une seule fois"]
    assert len(plans.sent) == 1


def test_a_stop_in_the_middle_loses_and_doubles_nothing(
    plans: Later, chat: Chat, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = chat.group(team.employee, team.finance)
    plans.plan(team.employee, group, "Malgré l'arrêt")
    with monkeypatch.context() as patch:

        def stop(*_: Any) -> None:
            raise RuntimeError("arrêt")

        patch.setattr(later.delivery, "announce", stop)
        plans.work()
    assert chat.read(team.finance, group) == [] and plans.sent == []
    assert plans.upcoming(team.employee)["scheduled"][0]["state"] == "waiting"
    plans.work(SOON + timedelta(minutes=1))
    assert plans.bodies(team.finance, group) == ["Malgré l'arrêt"]


def test_one_unreadable_message_does_not_hold_the_others(
    plans: Later, chat: Chat, team: Team, migrator_engine: Engine
) -> None:
    group = chat.group(team.employee, team.finance)
    broken = plans.plan(team.employee, group, "Illisible").json()["id"]
    plans.plan(team.employee, group, "Lisible")
    with migrator_engine.begin() as c:
        c.execute(
            text("UPDATE jini.scheduled_messages SET body = '\\x00' WHERE id = :id"), {"id": broken}
        )
    plans.work()
    assert plans.bodies(team.finance, group) == ["Lisible"]


def test_it_can_be_changed_then_cancelled(plans: Later, chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    identifier = plans.plan(team.employee, group, "Brouillon").json()["id"]
    moved = {"body": "Version finale", "send_at": (plans.now + 2 * SOON).isoformat()}
    changed = chat.post(team.employee, f"/scheduled/{identifier}/edit", moved)
    assert changed.status_code == 200 and changed.json()["body"] == "Version finale"
    plans.work()
    assert chat.read(team.finance, group) == []

    assert chat.post(team.employee, f"/scheduled/{identifier}/cancel").status_code == 200
    plans.work(2 * SOON)
    assert chat.read(team.finance, group) == []
    with chat.engine.connect() as c:
        kept = c.execute(
            text("SELECT body, state FROM jini.scheduled_messages WHERE id = :id"),
            {"id": identifier},
        ).one()
    assert tuple(kept) == (None, "cancelled")
    for path, body in ((f"/scheduled/{identifier}/edit", moved), ("/cancel", None)):
        path = path if path.startswith("/scheduled") else f"/scheduled/{identifier}{path}"
        assert _code(chat.post(team.employee, path, body)) == "scheduled_settled"


def test_a_planned_message_belongs_to_its_author(plans: Later, chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    identifier = plans.plan(team.employee, group, "Le mien").json()["id"]
    moved = {"body": "Détourné", "send_at": (plans.now + SOON).isoformat()}
    # Un participant et le Président : la même réponse que pour un envoi inconnu.
    for sub in (team.finance, team.president):
        for found in (identifier, uuid.uuid4()):
            for answer in (
                chat.post(sub, f"/scheduled/{found}/edit", moved),
                chat.post(sub, f"/scheduled/{found}/cancel"),
            ):
                assert (answer.status_code, _code(answer)) == (404, "scheduled_not_found")
    # Prévoir chez les autres.
    assert plans.plan(team.president, group, "Intrus").status_code == 404
    assert plans.upcoming(team.employee)["scheduled"][0]["body"] == "Le mien"


def test_the_text_is_encrypted_until_it_leaves(plans: Later, chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    private = "Le code est mangue-4471"
    plans.plan(team.employee, group, private)
    query = text("SELECT body FROM jini.scheduled_messages")
    with chat.engine.connect() as c:
        assert private.encode() not in bytes(c.execute(query).scalar_one())
    plans.work()
    with chat.engine.connect() as c:
        assert c.execute(query).scalar_one() is None


def test_someone_removed_meanwhile_sends_nothing(plans: Later, chat: Chat, team: Team) -> None:
    group = chat.group(team.president, team.finance, team.employee)
    plans.plan(team.employee, group, "Trop tard")
    removed = chat.post(
        team.president,
        f"/conversations/{group}/participants/remove",
        {"person_id": chat.id(team.employee)},
    )
    assert removed.status_code == 200, removed.text
    plans.work()
    assert "Trop tard" not in plans.bodies(team.finance, group)
    # Encore active : prévenue, et son texte lui reste.
    assert [(who, title) for who, title, _ in plans.personal] == [
        (chat.id(team.employee), "Message non envoyé")
    ]
    (kept,) = plans.upcoming(team.employee)["scheduled"]
    assert (kept["state"], kept["body"]) == ("refused", "Trop tard")
    assert chat.get(team.employee).json()["later"] == 1
    again = {"body": "J'insiste", "send_at": (plans.now + SOON).isoformat()}
    assert chat.post(team.employee, f"/scheduled/{kept['id']}/edit", again).status_code == 404


def test_someone_who_left_sends_nothing_and_is_not_told(
    plans: Later, chat: Chat, team: Team, migrator_engine: Engine
) -> None:
    group = chat.group(team.employee, team.finance)
    planned = plans.plan(team.employee, group, "Après mon départ").json()["id"]
    plans.remind(team.employee, chat.say(team.finance, group, "À revoir")["id"])
    with migrator_engine.begin() as c:
        c.execute(
            text("UPDATE jini.users SET status = 'disabled' WHERE id = :id"),
            {"id": chat.id(team.employee)},
        )
    plans.work()
    assert plans.bodies(team.finance, group) == ["À revoir"]
    assert plans.personal == [] and planned not in plans.sent


def test_an_hour_late_the_author_decides(plans: Later, chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    plans.plan(team.employee, group, "Juste à temps")
    plans.work(SOON + timedelta(hours=1))
    assert plans.bodies(team.finance, group) == ["Juste à temps"]

    identifier = plans.plan(team.employee, group, "Périmé ?").json()["id"]
    plans.work(SOON + timedelta(hours=1, minutes=1))
    assert plans.bodies(team.finance, group) == ["Juste à temps"]
    assert plans.upcoming(team.employee)["scheduled"][0]["state"] == "late"
    assert plans.personal[0][:2] == (chat.id(team.employee), "Message non envoyé")
    # Il l'envoie maintenant.
    now = {"body": "Toujours vrai", "send_at": plans.now.isoformat()}
    assert chat.post(team.employee, f"/scheduled/{identifier}/edit", now).status_code == 200
    assert chat.get(team.employee).json()["later"] == 0
    plans.work(timedelta(0))
    assert plans.bodies(team.finance, group) == ["Juste à temps", "Toujours vrai"]


def test_a_reply_planned_before_the_plain_channels_quotes_its_message(
    plans: Later, chat: Chat, team: Team, migrator_engine: Engine
) -> None:
    general = _general(chat, team.employee)
    root = chat.say(team.finance, general, "Sujet")["id"]
    refused = plans.plan(team.employee, general, "Non", thread_id=root)
    assert (refused.status_code, _code(refused)) == (422, "threads_closed")
    planned = plans.plan(team.employee, general, "Ma réponse").json()["id"]
    with migrator_engine.begin() as c:
        c.execute(
            text("UPDATE jini.scheduled_messages SET thread_id = :r WHERE id = :m"),
            {"r": root, "m": planned},
        )
    plans.work()
    last = chat.read(team.finance, general)[-1]
    assert (last["body"], last["reply_to"]["id"]) == ("Ma réponse", root)


def test_a_member_of_another_department_loses_the_channel(
    plans: Later, chat: Chat, office: Office, migrator_engine: Engine
) -> None:
    team = office.team
    lines = chat.get(office.head).json()
    mine = next(t["id"] for t in lines["teams"] if t["kind"] == "department")
    channel = next(c["id"] for c in lines["conversations"] if c["team_id"] == mine)
    plans.plan(team.employee, channel, "Depuis mon ancien pôle")
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "UPDATE jini.function_assignments SET department_id = NULL "
                "WHERE user_id = :id AND function = 'employee'"
            ),
            {"id": chat.id(team.employee)},
        )
    plans.work()
    assert chat.read(office.head, channel) == []


@pytest.mark.parametrize(
    "wait", [timedelta(minutes=-5), timedelta(days=400)], ids=["past", "too-far"]
)
def test_the_moment_is_ahead_and_within_a_year(
    plans: Later, chat: Chat, team: Team, wait: timedelta
) -> None:
    group = chat.group(team.employee, team.finance)
    message = chat.say(team.finance, group, "À revoir")["id"]
    refused = plans.plan(team.employee, group, "Quand ?", send_at=(plans.now + wait).isoformat())
    assert (refused.status_code, _code(refused)) == (422, "moment_refused")
    assert _code(plans.remind(team.employee, message, wait)) == "moment_refused"
    naive = plans.plan(team.employee, group, "Sans fuseau", send_at="2030-01-01T08:00:00")
    assert naive.status_code == 422


def test_the_queue_is_limited(
    plans: Later, chat: Chat, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("jini.messaging.later_routes.MAX_WAITING", 2)
    group = chat.group(team.employee, team.finance)
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(lambda n: plans.plan(team.employee, group, f"n° {n}"), range(4)))
    assert sorted(a.status_code for a in answers) == [201, 201, 409, 409]


# --- Me le rappeler ---


def test_a_reminder_rings_once_for_one_person(plans: Later, chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance, team.president)
    message = chat.say(team.finance, group, "Relire le contrat")["id"]
    assert plans.remind(team.employee, message).status_code == 200
    assert plans.upcoming(team.finance)["reminders"] == []
    assert chat.get(team.employee).json()["later"] == 0
    plans.work()
    plans.work(SOON + timedelta(minutes=1))
    ((who, title, preview),) = plans.personal
    assert (who, title) == (chat.id(team.employee), "Rappel")
    assert preview.endswith("Relire le contrat")
    (due,) = plans.upcoming(team.employee)["reminders"]
    assert due["due"] and due["message"]["message_id"] == message
    assert chat.get(team.employee).json()["later"] == 1
    # C'est fait.
    assert plans.remind(team.employee, message, None).status_code == 200
    assert plans.upcoming(team.employee)["reminders"] == []


def test_a_new_reminder_replaces_the_first(plans: Later, chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    message = chat.say(team.finance, group, "Plus tard")["id"]
    plans.remind(team.employee, message)
    plans.remind(team.employee, message, 2 * SOON)
    plans.work()
    assert plans.personal == []
    plans.work(2 * SOON)
    assert len(plans.personal) == 1


def test_a_reminder_follows_access(plans: Later, chat: Chat, team: Team) -> None:
    group = chat.group(team.president, team.finance, team.employee)
    deleted = chat.say(team.finance, group, "Supprimé")["id"]
    closed = chat.say(team.finance, group, "Conversation quittée")["id"]
    # Un message d'autrui : la même réponse que pour un message inconnu.
    for target in (deleted, str(uuid.uuid4())):
        assert plans.remind(team.founder, target).status_code == 404
    plans.remind(team.employee, deleted)
    plans.remind(team.employee, closed)
    chat.post(team.finance, f"/messages/{deleted}/delete")
    assert len(plans.upcoming(team.employee)["reminders"]) == 1
    chat.post(
        team.president,
        f"/conversations/{group}/participants/remove",
        {"person_id": chat.id(team.employee)},
    )
    assert plans.upcoming(team.employee)["reminders"] == []
    plans.work()
    assert plans.personal == []


# --- Temps réel, conservation, base ---


def test_only_the_person_concerned_hears_of_it(
    plans: Later, chat: Chat, team: Team, hub: Hub
) -> None:
    group = chat.group(team.employee, team.finance)
    message = chat.say(team.finance, group, "À revoir")["id"]
    plans.remind(team.employee, message)

    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        mine = hub.open(uuid.UUID(chat.id(team.employee)), loop)
        other = hub.open(uuid.UUID(chat.id(team.finance)), loop)
        assert mine and other
        await asyncio.sleep(0.5)
        await asyncio.to_thread(plans.work)
        assert await _next(mine) == {"kind": "later"}
        await asyncio.sleep(0.2)
        while not other.events.empty():
            assert json.loads(other.events.get_nowait())["kind"] in ("resync", "presence")

    asyncio.run(scenario())


def test_an_undecided_text_is_erased_after_thirty_days(
    plans: Later, chat: Chat, team: Team, purge_engine: Engine
) -> None:
    group = chat.group(team.employee, team.finance)
    plans.plan(team.employee, group, "Oublié")
    plans.work(timedelta(hours=3))
    settled = plans.now + timedelta(hours=3)
    purge(purge_engine, plans.settings, settled + timedelta(days=29))
    assert len(plans.upcoming(team.employee)["scheduled"]) == 1
    purge(purge_engine, plans.settings, settled + timedelta(days=31))
    assert plans.upcoming(team.employee)["scheduled"] == []
    with chat.engine.connect() as c:
        assert c.execute(text("SELECT body FROM jini.scheduled_messages")).scalar_one() is None


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM jini.scheduled_messages",
        "DELETE FROM jini.message_reminders",
        "UPDATE jini.scheduled_messages SET author_id = author_id",
        "UPDATE jini.scheduled_messages SET conversation_id = conversation_id",
        "UPDATE jini.message_reminders SET user_id = user_id",
    ],
)
def test_the_application_role_cannot_redirect_them(app_engine: Engine, statement: str) -> None:
    with pytest.raises(DBAPIError), app_engine.begin() as c:
        c.execute(text(statement))


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM jini.scheduled_messages",
        "UPDATE jini.scheduled_messages SET send_at = send_at",
        "SELECT * FROM jini.message_reminders",
    ],
)
def test_the_purge_role_only_empties_them(purge_engine: Engine, statement: str) -> None:
    with pytest.raises(DBAPIError), purge_engine.begin() as c:
        c.execute(text(statement))
