"""Failles trouvées par l'audit de la messagerie (docs/security/2026-12-22-audit-messagerie.md).
Un test par faille, du même nom. Noms inventés."""

import asyncio
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import file_samples as samples
import httpx2 as httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import SecretStr
from sqlalchemy import Engine, event, text
from sqlalchemy.orm import Session

from jini.capital.holdings import effective_shares_of
from jini.config import Settings
from jini.files.storage import MemoryFileStore
from jini.http.route_check import iter_api_routes
from jini.identity.roles import Capacity
from jini.identity.sessions import COOKIE_SESSION, require_csrf
from jini.messaging import access, later, push, routes, service
from jini.messaging.cipher import Cipher
from jini.messaging.models import Message
from jini.messaging.realtime import Hub
from jini.retention import end_expired_sessions, purge

from .capital_support import Team, _code
from .test_factor_resets import numeric_subject as numeric_subject
from .test_factor_resets import resetter as resetter
from .test_factor_resets import sender as sender
from .test_messaging import Chat
from .test_messaging import chat as chat
from .test_messaging import hub as hub
from .test_messaging import shares as shares
from .test_messaging_comfort import _profiles
from .test_vault import store as store

NO_MESSAGING = (("employee", frozenset[str](), frozenset({"messaging.use"})),)


class Phones:
    """Des appareils enregistrés, et ceux que joint la notification d'un message."""

    def __init__(self, chat: Chat, application: Any) -> None:
        raw = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32)
        self.chat, self.application = chat, application
        self.quiet: Settings = application.state.settings
        self.settings = self.quiet.model_copy(
            update={"push_vapid_private_key": SecretStr(push.b64(raw))}
        )

    def add(self, sub: str, name: str, **more: Any) -> Any:
        point = (
            ec.generate_private_key(ec.SECP256R1())
            .public_key()
            .public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        )
        body = {
            "endpoint": f"https://fcm.googleapis.com/{name}",
            "public_key": push.b64(point),
            "auth_secret": push.b64(b"0" * 16),
            **more,
        }
        self.application.state.settings = self.settings
        try:
            return self.chat.post(sub, "/devices", body)
        finally:
            # L'envoi automatique ne joint personne pendant un test.
            self.application.state.settings = self.quiet

    def reached(
        self, message: str, answer: Callable[[httpx.Request], httpx.Response] | None = None
    ) -> list[str]:
        called: list[str] = []

        def record(request: httpx.Request) -> httpx.Response:
            called.append(request.url.path.removeprefix("/"))
            return answer(request) if answer else httpx.Response(201)

        push.send_message(
            self.chat.engine,
            self.settings,
            uuid.UUID(message),
            title="Awa",
            preview="Bonjour",
            at=self.chat.team.clock.now,
            transport=httpx.MockTransport(record),
        )
        return sorted(called)


@pytest.fixture
def phones(chat: Chat, application: Any) -> Iterator[Phones]:
    found = Phones(chat, application)
    yield found
    application.state.settings = found.quiet


# --- M1 : téléphone volé ---


def test_m1_a_factor_reset_silences_every_device(
    chat: Chat,
    team: Team,
    phones: Phones,
    resetter: Any,
    sender: Any,
    numeric_subject: Callable[[], str],
) -> None:
    employee = chat.id(team.employee)
    assert phones.add(team.employee, "vole").status_code == 200
    group = chat.group(team.finance, team.employee)
    assert phones.reached(chat.say(team.finance, group, "Avant")["id"]) == ["vole"]
    client, csrf = team.as_(team.president)
    body = {"person_id": employee, "reason": "Téléphone volé", "method": "video"}
    numeric_subject()
    assert client.post("/api/factor-resets", json=body, headers=csrf).status_code == 201
    assert phones.reached(chat.say(team.finance, group, "Après")["id"]) == []


def test_m1_signing_out_silences_the_devices_of_that_session(
    chat: Chat, team: Team, phones: Phones, migrator_engine: Engine
) -> None:
    phones.add(team.employee, "ici")
    phones.add(team.employee, "ailleurs")
    with migrator_engine.begin() as c:
        c.execute(
            text("UPDATE jini.push_subscriptions SET session_id = :s WHERE endpoint LIKE :e"),
            {"s": uuid.uuid4(), "e": "%ailleurs"},
        )
    group = chat.group(team.finance, team.employee)
    client, csrf = team.as_(team.employee)
    assert client.post("/api/auth/logout", headers=csrf).status_code == 200
    assert phones.reached(chat.say(team.finance, group, "Après")["id"]) == ["ailleurs"]


def test_m1_one_gesture_silences_all_my_devices_and_only_mine(
    chat: Chat, team: Team, phones: Phones
) -> None:
    for sub, name in ((team.employee, "a"), (team.employee, "b"), (team.president, "autre")):
        phones.add(sub, name)
    group = chat.group(team.finance, team.employee, team.president)
    assert chat.post(team.employee, "/devices/silence").status_code == 200
    assert phones.reached(chat.say(team.finance, group, "Après")["id"]) == ["autre"]


# --- M2 : droit « messagerie » retiré à un rôle ---


def test_m2_a_withdrawn_right_stops_everything(
    chat: Chat,
    team: Team,
    phones: Phones,
    migrator_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _profiles(chat, migrator_engine, team.employee)
    phones.add(team.employee, "employe")
    group = chat.group(team.finance, team.employee)
    soon = team.clock.now + timedelta(minutes=5)
    plan = {"body": "Prévu", "send_at": soon.isoformat()}
    assert chat.post(team.employee, f"/conversations/{group}/scheduled", plan).status_code == 201
    monkeypatch.setattr("jini.identity.permissions.role_rights", lambda _db: NO_MESSAGING)
    assert chat.get(team.employee).status_code == 403
    assert phones.reached(chat.say(team.finance, group, "Confidentiel")["id"]) == []
    later.run(chat.engine, phones.quiet, soon)
    assert [m["body"] for m in chat.read(team.finance, group)] == ["Confidentiel"]
    people = {p["id"]: p for p in chat.get(team.finance).json()["people"]}
    assert not people[chat.id(team.employee)]["contact"]


# --- M4 : coût de l'accueil ---


def test_m4_the_home_costs_the_same_whatever_the_headcount(
    chat: Chat, team: Team, create_user: Any, assign: Any, application: Any
) -> None:
    from jini.db.session import engine_for

    engine = engine_for(application.state.settings, application.state)
    chat.get(team.employee)
    counted: list[str] = []

    def count(*args: Any) -> None:
        counted.append(args[2])

    def cost() -> int:
        counted.clear()
        event.listen(engine, "before_cursor_execute", count)
        try:
            assert chat.get(team.employee).status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", count)
        return len(counted)

    before = cost()
    for _ in range(8):
        assign(create_user(), capacity=Capacity.FOUNDER)
    assert before > 0 and cost() == before


def test_m4_each_person_has_a_limit(
    chat: Chat, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = chat.group(team.president, team.employee, team.finance)
    monkeypatch.setattr(access.act_limit, "maximum", 2)
    monkeypatch.setattr(routes.overview_limit, "maximum", 2)
    path = f"/conversations/{group}/messages"
    assert [chat.post(team.employee, path, {"body": "x"}).status_code for _ in range(3)] == [
        201,
        201,
        429,
    ]
    assert chat.post(team.finance, path, {"body": "y"}).status_code == 201
    assert len(chat.read(team.finance, group)) == 3
    assert [chat.get(team.employee).status_code for _ in range(3)][-1] == 429


# --- Faibles ---


@pytest.mark.parametrize("name", ["a\nb", "a b", "a\x00b", "a\x7fb", "é"])
def test_f1_a_malformed_address_is_refused(team: Team, phones: Phones, name: str) -> None:
    assert _code(phones.add(team.employee, name)) == "device_refused"


def test_f1_one_faulty_device_does_not_silence_the_others(
    chat: Chat, team: Team, phones: Phones
) -> None:
    for sub, name in ((team.employee, "faute"), (team.president, "un"), (team.founder, "deux")):
        phones.add(sub, name)
    group = chat.group(team.finance, team.employee, team.president, team.founder)

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/faute":
            raise ValueError("appareil fautif")
        return httpx.Response(201)

    message = chat.say(team.finance, group, "Bonjour")["id"]
    assert phones.reached(message, answer) == ["deux", "faute", "un"]


def test_f2_the_eleventh_device_replaces_the_oldest(
    chat: Chat, team: Team, phones: Phones, migrator_engine: Engine
) -> None:
    for n in range(push.MAX_DEVICES):
        phones.add(team.employee, f"n{n}")
        with migrator_engine.begin() as c:
            c.execute(
                text(
                    "UPDATE jini.push_subscriptions SET updated_at = updated_at "
                    "- make_interval(hours => :h) WHERE endpoint LIKE :e"
                ),
                {"h": 20 - n, "e": f"%/n{n}"},
            )
    phones.add(team.employee, "dernier")
    group = chat.group(team.finance, team.employee)
    reached = phones.reached(chat.say(team.finance, group, "Bonjour")["id"])
    assert len(reached) == push.MAX_DEVICES
    assert "dernier" in reached and "n0" not in reached


def test_f3_a_busy_stream_ends_with_its_session(
    chat: Chat, team: Team, application: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(routes, "HEARTBEAT_SECONDS", 1)
    group = chat.group(team.finance, team.employee)
    client, csrf = team.as_(team.employee)
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "https",
        "path": "/api/messaging/stream",
        "raw_path": b"/api/messaging/stream",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", str(client.base_url.host).encode()),
            (b"cookie", f"{COOKIE_SESSION}={client.cookies.get(COOKIE_SESSION)}".encode()),
        ],
        "client": ("127.0.0.1", 1),
        "server": (client.base_url.host, 443),
    }

    async def scenario() -> None:
        opened, gone, asked = asyncio.Event(), asyncio.Event(), False

        async def receive() -> dict[str, Any]:
            nonlocal asked
            if not asked:
                asked = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await gone.wait()
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.body":
                opened.set()

        stream = asyncio.create_task(application(scope, receive, send))
        await asyncio.wait_for(opened.wait(), 10)
        await asyncio.to_thread(client.post, "/api/auth/logout", headers=csrf)
        # Des événements sans arrêt : jamais une seconde de silence.
        for _ in range(20):
            await asyncio.to_thread(chat.post, team.finance, f"/conversations/{group}/typing")
            await asyncio.sleep(0.2)
            if stream.done():
                break
        ended = stream.done()
        gone.set()
        await asyncio.wait_for(stream, 10)
        assert ended

    try:
        asyncio.run(scenario())
    finally:
        application.state.messaging_hub.stop()


def test_f4_without_receipts_the_stream_says_nothing(
    chat: Chat, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Une lecture ne s'annonce qu'aux auteurs de ce qui est lu, et jamais à qui a coupé « Vu »."""
    group = chat.group(team.employee, team.finance, team.president)
    told: list[tuple[str, str]] = []
    monkeypatch.setattr(
        service, "announce_to", lambda _db, kind, person, **_: told.append((kind, str(person)))
    )

    def read(sub: str) -> None:
        seq = chat.say(team.employee, group, "Bonjour")["seq"]
        chat.post(sub, f"/conversations/{group}/read", {"seq": seq})

    read(team.finance)
    assert told == [("read", chat.id(team.employee))]
    chat.post(team.employee, "/preferences", {"read_receipts": False})
    read(team.finance)
    chat.post(team.employee, "/preferences", {"read_receipts": True})
    chat.post(team.finance, "/preferences", {"read_receipts": False})
    read(team.finance)
    assert len(told) == 1


def test_who_hides_their_typing_does_not_see_others(chat: Chat, team: Team, hub: Hub) -> None:
    group = chat.group(team.employee, team.finance, team.president)
    chat.post(team.employee, "/preferences", {"show_typing": False})

    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        without = hub.open(uuid.UUID(chat.id(team.employee)), loop)
        showing = hub.open(uuid.UUID(chat.id(team.president)), loop)
        assert without and showing
        by = chat.id(team.finance)
        payload = f'{{"kind": "typing", "conversation": "{group}", "by": "{by}"}}'
        await asyncio.to_thread(hub.deliver, payload)
        await asyncio.sleep(0.2)

        def heard(stream: Any) -> bool:
            events = []
            while not stream.events.empty():
                events.append(stream.events.get_nowait())
            return any('"typing"' in e for e in events)

        assert heard(showing) and not heard(without)

    try:
        asyncio.run(scenario())
    finally:
        hub.stop()


def test_f5_a_message_being_sent_stays_before_an_arrival(
    chat: Chat, team: Team, app_engine: Engine, application: Any
) -> None:
    group = chat.group(team.employee, team.president)
    box = Cipher(application.state.settings.message_keys.get_secret_value())
    identifier = uuid.uuid4()
    arrival = {"person_id": chat.id(team.finance), "share_history": False}
    with ThreadPoolExecutor(1) as pool:
        with Session(app_engine) as db, db.begin():
            service.hold(db, uuid.UUID(group))
            db.add(
                Message(
                    id=identifier,
                    conversation_id=uuid.UUID(group),
                    author_id=uuid.UUID(chat.id(team.president)),
                    kind="text",
                    body=box.encrypt("Avant votre arrivée".encode(), identifier),
                    created_at=team.clock.now,
                )
            )
            db.flush()
            joining = pool.submit(
                chat.post, team.employee, f"/conversations/{group}/participants", arrival
            )
            with pytest.raises(TimeoutError):
                joining.result(1)  # Elle attend la fin de l'envoi.
        assert joining.result(10).status_code == 200
    assert chat.read(team.finance, group) == []


def test_f6_a_former_account_is_named_only_where_it_wrote(
    chat: Chat, team: Team, migrator_engine: Engine
) -> None:
    gone = chat.id(team.employee)
    _profiles(chat, migrator_engine, team.employee)
    shared = chat.direct(team.employee, team.finance)
    chat.say(team.employee, shared, "Bonjour")
    with migrator_engine.begin() as c:
        c.execute(text("UPDATE jini.users SET status = 'disabled' WHERE id = :id"), {"id": gone})
    named = {p["id"]: p for p in chat.get(team.finance).json()["people"]}
    assert named[gone]["photo"] is None and not named[gone]["member"]
    assert gone not in {p["id"] for p in chat.get(team.associate).json()["people"]}


def test_f7_the_planned_text_of_someone_who_left_is_erased(
    chat: Chat, team: Team, app_engine: Engine, migrator_engine: Engine, settings: Settings
) -> None:
    group = chat.group(team.employee, team.finance)
    far = {"body": "Dans six mois", "send_at": (team.clock.now + timedelta(days=180)).isoformat()}
    for sub in (team.employee, team.finance):
        assert chat.post(sub, f"/conversations/{group}/scheduled", far).status_code == 201
    with migrator_engine.begin() as c:
        c.execute(
            text("UPDATE jini.users SET status = 'disabled' WHERE id = :id"),
            {"id": chat.id(team.employee)},
        )
    end_expired_sessions(app_engine, settings, team.clock.now)
    with app_engine.connect() as c:
        rows = c.execute(
            text("SELECT author_id, body IS NULL, state FROM jini.scheduled_messages")
        ).all()
    assert {(str(a), empty, state) for a, empty, state in rows} == {
        (chat.id(team.employee), True, "cancelled"),
        (chat.id(team.finance), False, "waiting"),
    }


def test_f8_names_are_visible_and_on_one_line(chat: Chat, team: Team) -> None:
    people = [chat.id(team.finance)]
    for name in ("\u200b\u202e", "\x00", " \n "):
        assert (
            chat.post(team.employee, "/groups", {"name": name, "people": people}).status_code == 422
        )
    made = chat.post(team.employee, "/groups", {"name": "Projet\u202e\nAkanda", "people": people})
    assert made.status_code == 201
    assert chat.line(team.finance, made.json()["id"])["name"] == "Projet Akanda"


@pytest.mark.parametrize("bound", ["before", "after"])
def test_f8_an_enormous_number_is_refused(chat: Chat, team: Team, bound: str) -> None:
    group = chat.group(team.employee, team.finance)
    path = f"/conversations/{group}/messages"
    assert chat.get(team.employee, path, params={bound: 10**30}).status_code == 422


def test_f9_pinning_needs_the_right_to_write(
    chat: Chat, team: Team, migrator_engine: Engine
) -> None:
    direct = chat.direct(team.associate, team.founder)
    message = chat.say(team.associate, direct, "Bonjour")["id"]
    with migrator_engine.begin() as c:
        c.execute(
            text("UPDATE jini.users SET status = 'disabled' WHERE id = :id"),
            {"id": chat.id(team.founder)},
        )
    path = f"/conversations/{direct}/messages"
    assert chat.post(team.associate, path, {"body": "Encore"}).status_code == 403
    assert (
        chat.post(team.associate, f"/messages/{message}/pin", {"pinned": True}).status_code == 403
    )


def test_m3_a_deleted_message_can_still_be_reported(chat: Chat, team: Team) -> None:
    direct = chat.direct(team.employee, team.finance)
    message = chat.say(team.employee, direct, "Menace")["id"]
    chat.post(team.employee, f"/messages/{message}/delete")
    sent = chat.post(team.finance, f"/messages/{message}/report", {"reason": "Menace"})
    assert sent.status_code == 201
    (report,) = chat.get(team.president, "/reports").json()["reports"]
    shown = chat.get(team.president, f"/reports/{report['id']}").json()["messages"]
    assert [m["body"] for m in shown if m["reported"]] == ["Menace"]


# --- Décisions du porteur du 22/12/2026 ---


def test_a_correction_before_the_report_hides_nothing(
    chat: Chat, team: Team, migrator_engine: Engine
) -> None:
    group = chat.group(team.employee, team.finance)
    neighbour = chat.say(team.employee, group, "Voisin, avant")["id"]
    threat = chat.say(team.employee, group, "Très vieux texte")["id"]
    chat.post(team.employee, f"/messages/{threat}/edit", {"body": "Menace"})
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "UPDATE jini.message_versions SET replaced_at = replaced_at - interval '31 days' "
                "WHERE message_id = :m"
            ),
            {"m": threat},
        )
    for target, body in ((neighbour, "Voisin, après"), (threat, "Bonjour")):
        chat.post(team.employee, f"/messages/{target}/edit", {"body": body})
    team.clock.now += timedelta(minutes=1)
    reason = {"reason": "Menace"}
    assert chat.post(team.finance, f"/messages/{threat}/report", reason).status_code == 201
    team.clock.now += timedelta(minutes=1)
    chat.post(team.employee, f"/messages/{threat}/edit", {"body": "Après coup"})
    (report,) = chat.get(team.president, "/reports").json()["reports"]
    shown = chat.get(team.president, f"/reports/{report['id']}").json()["messages"]
    assert [(m["body"], [r["body"] for r in m["replaced"]]) for m in shown] == [
        ("Voisin, après", ["Voisin, avant"]),
        ("Bonjour", ["Menace"]),
    ]
    # Ailleurs que dans le signalement, personne ne lit l'ancien texte.
    assert "Menace" not in chat.get(team.finance, f"/conversations/{group}/messages").text


def test_someone_removed_reads_only_their_own_time_for_30_days(
    chat: Chat, team: Team, app_engine: Engine
) -> None:
    group = chat.group(team.finance, team.president)
    before = chat.say(team.finance, group, "Avant son arrivée")["id"]
    joins = {"person_id": chat.id(team.employee), "share_history": False}
    chat.post(team.finance, f"/conversations/{group}/participants", joins)
    during = chat.say(team.finance, group, "Menace")["id"]
    team.clock.now += timedelta(minutes=1)
    leaves = {"person_id": chat.id(team.employee)}
    removed = chat.post(team.finance, f"/conversations/{group}/participants/remove", leaves)
    assert removed.status_code == 200
    team.clock.now += timedelta(minutes=1)
    after = chat.say(team.finance, group, "Après son départ")["id"]
    chat.post(team.finance, f"/messages/{during}/edit", {"body": "Corrigé après son départ"})
    chat.post(team.finance, f"/conversations/{group}/name", {"name": "Nouveau nom"})
    team.clock.now += timedelta(minutes=1)

    (former,) = chat.get(team.employee).json()["former"]
    assert former["name"] != "Nouveau nom"
    page = chat.get(team.employee, f"/former/{former['id']}").json()
    assert [m["body"] for m in page["messages"]] == ["Menace"]
    # Le passage n'ouvre rien à une autre personne, ni la conversation elle-même.
    assert chat.get(team.founder, f"/former/{former['id']}").status_code == 404
    assert chat.get(team.employee, f"/conversations/{group}").status_code == 404
    assert chat.get(team.employee, f"/conversations/{group}/messages").status_code == 404

    # Aucune écriture.
    for path, body in (
        (f"/conversations/{group}/messages", {"body": "Retour"}),
        (f"/conversations/{group}/scheduled", {"body": "x", "send_at": "2027-01-10T08:00:00Z"}),
        (f"/conversations/{group}/typing", {}),
        (f"/messages/{during}/edit", {"body": "x"}),
        (f"/messages/{during}/delete", {}),
        (f"/messages/{during}/pin", {"pinned": True}),
        (f"/messages/{during}/reaction", {"reaction": "like", "active": True}),
        (f"/messages/{during}/save", {"saved": True}),
    ):
        assert chat.post(team.employee, path, body).status_code == 404, path

    reason = {"reason": "Menace"}
    for hidden in (before, after):
        assert chat.post(team.employee, f"/messages/{hidden}/report", reason).status_code == 404
    assert chat.post(team.employee, f"/messages/{during}/report", reason).status_code == 201
    (report,) = chat.get(team.president, "/reports").json()["reports"]
    shown = chat.get(team.president, f"/reports/{report['id']}").json()["messages"]
    assert len(shown) == 1 and shown[0]["replaced"][0]["body"] == "Menace"

    with app_engine.connect() as c:
        left = c.execute(
            text("SELECT left_at FROM jini.conversation_participants WHERE id = :i"),
            {"i": former["id"]},
        ).scalar_one()
    me = uuid.UUID(chat.id(team.employee))
    with Session(app_engine) as db:
        for days, count in ((29, 1), (30, 0)):
            at = left + timedelta(days=days)
            person = service.person(db, me, at)
            assert len(service.former_passages(db, person, at)) == count
            found = service.former_message(db, person, uuid.UUID(during), at)
            assert (found is not None) == bool(count)


def test_files_of_a_former_group_follow_the_same_limits(chat: Chat, team: Team) -> None:
    group = chat.group(team.finance, team.employee, team.president)
    file = chat.attach(team.finance, "photo.png", samples.PNG).json()["id"]
    chat.say(team.finance, group, "Photo", attachments=[file])
    leaves = {"person_id": chat.id(team.employee)}
    chat.post(team.finance, f"/conversations/{group}/participants/remove", leaves)
    late = chat.attach(team.finance, "tard.png", samples.PNG).json()["id"]
    chat.say(team.finance, group, "Trop tard", attachments=[late])
    assert chat.get(team.employee, f"/attachments/{file}").status_code == 200
    assert chat.get(team.employee, f"/attachments/{late}").status_code == 404


@pytest.mark.parametrize("status", ["disabled", "pending"])
def test_a_blocked_account_receives_no_notification(
    chat: Chat,
    team: Team,
    phones: Phones,
    app_engine: Engine,
    purge_engine: Engine,
    migrator_engine: Engine,
    status: str,
) -> None:
    phones.add(team.employee, "bloque")
    group = chat.group(team.finance, team.employee)
    me = uuid.UUID(chat.id(team.employee))
    with migrator_engine.begin() as c:
        c.execute(text("UPDATE jini.users SET status = :s WHERE id = :i"), {"s": status, "i": me})
    assert phones.reached(chat.say(team.finance, group, "Confidentiel")["id"]) == []

    # Même un appelant qui oublierait la règle : l'envoi passe par une seule fonction.
    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError("appareil joint")

    sent = push.send_personal(
        app_engine,
        phones.settings,
        me,
        title="Rappel",
        preview="Confidentiel",
        opens=None,
        at=team.clock.now,
        transport=httpx.MockTransport(refuse),
    )
    assert sent == 0

    # L'appareil est coupé au passage quotidien, puis effacé 30 jours après.
    end_expired_sessions(app_engine, phones.quiet, team.clock.now)
    count = text("SELECT count(*) FROM jini.push_subscriptions WHERE user_id = :i")
    for days, left in ((29, 1), (31, 0)):
        purge(purge_engine, phones.quiet, team.clock.now + timedelta(days=days))
        with app_engine.connect() as c:
            assert c.execute(count, {"i": me}).scalar_one() == left


def test_an_active_device_is_never_purged(
    chat: Chat, team: Team, phones: Phones, purge_engine: Engine
) -> None:
    phones.add(team.employee, "garde")
    group = chat.group(team.finance, team.employee)
    purge(purge_engine, phones.quiet, team.clock.now + timedelta(days=300))
    assert phones.reached(chat.say(team.finance, group, "Bonjour")["id"]) == ["garde"]


def test_a_device_of_another_kind_waits_for_its_sender(
    chat: Chat, team: Team, phones: Phones, migrator_engine: Engine
) -> None:
    phones.add(team.employee, "site")
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.push_subscriptions (user_id, kind, endpoint, updated_at) "
                "VALUES (:i, 'expo', 'ExponentPushToken[essai]', now())"
            ),
            {"i": chat.id(team.employee)},
        )
    group = chat.group(team.finance, team.employee)
    assert phones.reached(chat.say(team.finance, group, "Bonjour")["id"]) == ["site"]


def test_a_closed_report_loses_its_text_after_a_year(
    chat: Chat,
    team: Team,
    app_engine: Engine,
    purge_engine: Engine,
    migrator_engine: Engine,
    settings: Settings,
) -> None:
    group = chat.group(team.employee, team.finance)
    for body in ("Un", "Deux"):
        message = chat.say(team.employee, group, body)["id"]
        chat.post(team.finance, f"/messages/{message}/report", {"reason": "Menace"})
    newest, oldest = chat.get(team.president, "/reports").json()["reports"]
    path = f"/reports/{oldest['id']}"
    assert chat.post(team.president, f"{path}/close", {"reason": "Rappel"}).status_code == 200

    def closed_since(days: int) -> None:
        at = team.clock.now - timedelta(days=days)
        with migrator_engine.begin() as c:
            c.execute(
                text("UPDATE jini.message_reports SET closed_at = :at WHERE id = :i"),
                {"at": at, "i": oldest["id"]},
            )
        purge(purge_engine, settings, team.clock.now)

    closed_since(364)
    assert chat.get(team.president, path).json()["reason"] == "Menace"
    closed_since(367)
    # Avec le motif s'éteint l'accès aux messages transmis. L'autre, ouvert, attend toujours.
    assert chat.get(team.president, path).status_code == 404
    assert [r["id"] for r in chat.get(team.president, "/reports").json()["reports"]] == [
        newest["id"]
    ]
    with app_engine.connect() as c:
        rows = c.execute(
            text(
                "SELECT reason IS NULL, outcome IS NULL, erased_at IS NULL "
                "FROM jini.message_reports"
            )
        ).all()
    assert sorted(tuple(r) for r in rows) == [(False, True, True), (True, True, False)]


# --- Second audit (docs/security/2026-12-22-audit-messagerie.md) ---


def _remove(chat: Chat, by: str, group: str, who: str) -> None:
    body = {"person_id": chat.id(who)}
    done = chat.post(by, f"/conversations/{group}/participants/remove", body)
    assert done.status_code == 200


def _add(chat: Chat, by: str, group: str, who: str, *, share: bool) -> Any:
    body = {"person_id": chat.id(who), "share_history": share}
    return chat.post(by, f"/conversations/{group}/participants", body)


def _wait_for_lock(engine: Engine) -> None:
    waiting = text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted")
    for _ in range(100):
        with engine.connect() as c:
            if c.execute(waiting).scalar_one():
                return
        time.sleep(0.05)
    raise AssertionError("la demande n'attend pas le verrou")


@pytest.mark.parametrize("action", ["rejoin", "write", "rename", "edit", "react"])
def test_n1_n2_a_request_started_before_the_removal_is_refused(
    chat: Chat, team: Team, app_engine: Engine, action: str
) -> None:
    group = chat.group(team.finance, team.employee, team.president)
    mine = chat.say(team.employee, group, "Bonjour")["id"]
    me = chat.id(team.employee)
    path, body = {
        "rejoin": (
            f"/conversations/{group}/participants",
            {"person_id": me, "share_history": True},
        ),
        "write": (f"/conversations/{group}/messages", {"body": "Trop tard"}),
        "rename": (f"/conversations/{group}/name", {"name": "Trop tard"}),
        "edit": (f"/messages/{mine}/edit", {"body": "Trop tard"}),
        "react": (f"/messages/{mine}/reaction", {"reaction": "like", "active": True}),
    }[action]
    with ThreadPoolExecutor(1) as pool:
        with Session(app_engine) as db, db.begin():
            service.remove_participant(db, uuid.UUID(group), uuid.UUID(me), team.clock.now)
            request = pool.submit(chat.post, team.employee, path, body)
            _wait_for_lock(app_engine)
        assert request.result(10).status_code == 404
    assert chat.get(team.employee, f"/conversations/{group}/messages").status_code == 404
    assert [m["body"] for m in chat.read(team.finance, group)] == ["Bonjour"]


def test_n3_a_shared_history_closes_with_the_departure(chat: Chat, team: Team) -> None:
    group = chat.group(team.finance, team.president)
    before = chat.say(team.finance, group, "Avant")["id"]
    assert _add(chat, team.finance, group, team.employee, share=True).status_code == 200
    assert len(chat.read(team.employee, group)) == 1
    chat.say(team.finance, group, "Pendant")
    _remove(chat, team.finance, group, team.employee)
    (former,) = chat.get(team.employee).json()["former"]
    page = chat.get(team.employee, f"/former/{former['id']}").json()
    assert [m["body"] for m in page["messages"]] == ["Pendant"]
    reason = {"reason": "Menace"}
    assert chat.post(team.employee, f"/messages/{before}/report", reason).status_code == 404


def test_n4_a_correction_waiting_for_the_departure_comes_after_it(
    chat: Chat, team: Team, app_engine: Engine
) -> None:
    group = chat.group(team.finance, team.employee)
    message = chat.say(team.finance, group, "Texte d'alors")["id"]
    me = uuid.UUID(chat.id(team.employee))
    with ThreadPoolExecutor(1) as pool:
        with Session(app_engine) as db, db.begin():
            service.hold(db, uuid.UUID(group), alone=True)
            edit = pool.submit(
                chat.post, team.finance, f"/messages/{message}/edit", {"body": "Corrigé"}
            )
            _wait_for_lock(app_engine)
            team.clock.now += timedelta(milliseconds=5)
            service.remove_participant(db, uuid.UUID(group), me, team.clock.now)
        assert edit.result(10).status_code == 200
    (former,) = chat.get(team.employee).json()["former"]
    page = chat.get(team.employee, f"/former/{former['id']}").json()
    assert [m["body"] for m in page["messages"]] == ["Texte d'alors"]


def test_n5_a_hidden_history_names_nobody(chat: Chat, team: Team, migrator_engine: Engine) -> None:
    _profiles(chat, migrator_engine, team.employee)
    gone = chat.id(team.employee)
    group = chat.group(team.founder, team.employee)
    chat.say(team.employee, group, "Avant")
    _remove(chat, team.founder, group, team.employee)
    with migrator_engine.begin() as c:
        c.execute(text("UPDATE jini.users SET status = 'disabled' WHERE id = :i"), {"i": gone})
    _add(chat, team.founder, group, team.associate, share=False)
    assert gone not in {p["id"] for p in chat.get(team.associate).json()["people"]}
    assert gone in {p["id"] for p in chat.get(team.founder).json()["people"]}


def test_n6_a_role_without_the_right_gives_nothing(
    chat: Chat, team: Team, assign: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    assign(team.employee, capacity=Capacity.EXTERNAL_SHAREHOLDER)
    assert chat.get(team.employee).json()["can_create_group"]
    monkeypatch.setattr("jini.identity.permissions.role_rights", lambda _db: NO_MESSAGING)
    home = chat.get(team.employee)
    assert home.status_code == 200
    assert not home.json()["can_create_group"] and home.json()["teams"] == []


def test_n7_every_announced_action_counts(
    chat: Chat, team: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = chat.group(team.employee, team.finance)
    message = chat.say(team.employee, group, "x")["id"]
    monkeypatch.setattr(access.act_limit, "maximum", 0)
    for path, body in (
        (f"/messages/{message}/edit", {"body": "y"}),
        (f"/messages/{message}/reaction", {"reaction": "like", "active": True}),
        (f"/messages/{message}/pin", {"pinned": True}),
        (f"/messages/{message}/delete", {}),
        (f"/conversations/{group}/name", {"name": "z"}),
        (
            f"/conversations/{group}/participants",
            {"person_id": chat.id(team.president), "share_history": True},
        ),
        ("/groups", {"name": "z", "people": [chat.id(team.finance)]}),
    ):
        assert chat.post(team.employee, path, body).status_code == 429, path


def test_n8_shareholders_and_presence_cost_the_same(
    chat: Chat,
    team: Team,
    create_user: Any,
    assign: Any,
    application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from jini.db.session import engine_for

    monkeypatch.setattr("jini.identity.permissions.effective_shares_of", effective_shares_of)
    engine = engine_for(application.state.settings, application.state)
    chat.get(team.finance)
    counted: list[int] = []

    def count(*_: Any) -> None:
        counted.append(1)

    def cost(path: str) -> int:
        counted.clear()
        event.listen(engine, "before_cursor_execute", count)
        try:
            assert chat.get(team.finance, path).status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", count)
        return len(counted)

    center = application.state.messaging_hub = Hub(engine, team.clock)
    online = {uuid.UUID(chat.id(team.employee)), uuid.UUID(chat.id(team.associate))}
    monkeypatch.setattr(center, "online", lambda: frozenset(online))
    before = cost(""), cost("/presence")
    for _ in range(6):
        sub = create_user()
        assign(sub, capacity=Capacity.EXTERNAL_SHAREHOLDER)
        online.add(uuid.UUID(chat.id(sub)))
    assert (cost(""), cost("/presence")) == before


def test_n9_a_device_cut_everywhere_does_not_resume(chat: Chat, team: Team, phones: Phones) -> None:
    group = chat.group(team.finance, team.employee)

    def reached() -> list[str]:
        return phones.reached(chat.say(team.finance, group, "Bonjour")["id"])

    # Inconnu : la page ne l'enregistre pas d'elle-même.
    assert phones.add(team.employee, "tel", resume=True).json() == {"active": False}
    phones.add(team.employee, "tel")
    # Déconnexion, puis reconnexion : il reprend, et suit la nouvelle session.
    for _ in range(2):
        client, csrf = team.as_(team.employee)
        assert client.post("/api/auth/logout", headers=csrf).status_code == 200
        del team.clients[team.employee]
        assert reached() == []
        assert phones.add(team.employee, "tel", resume=True).json() == {"active": True}
        assert reached() == ["tel"]
    chat.post(team.employee, "/devices/silence")
    assert phones.add(team.employee, "tel", resume=True).json() == {"active": False}
    assert reached() == []
    # Un geste de la personne le réactive.
    assert phones.add(team.employee, "tel").json() == {"active": True}
    assert reached() == ["tel"]


@pytest.mark.parametrize(
    "name", ["\u0958" * 80, "\ufb2c" * 80, "\u200d", "\u3164", "\u2800", "\u0301"]
)
def test_n10_a_name_fits_and_shows(chat: Chat, team: Team, name: str) -> None:
    body = {"name": name, "people": [chat.id(team.finance)]}
    assert chat.post(team.employee, "/groups", body).status_code == 422


def test_n11_a_refused_forward_stores_nothing(
    chat: Chat, team: Team, store: MemoryFileStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = chat.group(team.employee, team.finance)
    file = chat.attach(team.employee, "photo.png", samples.PNG).json()["id"]
    message = chat.say(team.employee, group, "Photo", attachments=[file])["id"]
    put: list[str] = []
    monkeypatch.setattr(store, "put", lambda key, *_: put.append(key))
    monkeypatch.setattr(access.act_limit, "maximum", 0)
    body = {"conversation_id": group}
    assert chat.post(team.employee, f"/messages/{message}/forward", body).status_code == 429
    assert put == []


def test_every_modifying_route_checks_csrf(application: Any) -> None:
    """Exceptions : routes publiques, ouvertes par un lien personnel et sans cookie de session."""

    def checks(dependant: Any) -> bool:
        return any(d.call is require_csrf or checks(d) for d in dependant.dependencies)

    missing = {
        r.path
        for r in iter_api_routes(application)
        if r.methods - {"GET", "HEAD"} and not checks(r.route.dependant)
    }
    assert missing and all(p.startswith(("/api/sign/", "/api/signup/")) for p in missing)
