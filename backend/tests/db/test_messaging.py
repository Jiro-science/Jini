"""Messagerie (SPEC §6.L, #191) : périmètre sur chaque point d'entrée, retrait, associé extérieur,
chiffrement en base, correction, suppression et effacement, signalement, temps réel.
Noms inventés."""

import asyncio
import json
import logging
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any
from urllib.parse import quote

import file_samples as samples
import httpx2 as httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from jini.config import Settings
from jini.files.storage import MemoryFileStore
from jini.identity.roles import Capacity, Function
from jini.messaging import push, routes, service
from jini.messaging.realtime import LISTEN, RESYNC, Hub
from jini.messaging.reports import report_limit
from jini.messaging.routes import _still_allowed
from jini.retention import purge

from .capital_support import Team, _code
from .test_files import store as store
from .test_partners import _department

BASE = "/api/messaging"
PRIVATE_TEXT = "Le code du dépôt est mangue-4471"


@pytest.fixture(autouse=True)
def shares(monkeypatch: pytest.MonkeyPatch) -> None:
    """L'associé de l'équipe de test a des actions (RG-02)."""
    monkeypatch.setattr(
        "jini.identity.permissions.effective_shares_of", lambda _db, ids: dict.fromkeys(ids, 100)
    )


class Chat:
    def __init__(self, team: Team, engine: Engine) -> None:
        self.team, self.engine = team, engine

    def id(self, sub: str) -> str:
        return self.team.user_id(self.engine, sub)

    def get(self, sub: str, path: str = "", **kw: Any) -> Any:
        return self.team.as_(sub)[0].get(f"{BASE}{path}", **kw)

    def post(self, sub: str, path: str, body: Any = None) -> Any:
        client, csrf = self.team.as_(sub)
        return client.post(f"{BASE}{path}", json=body, headers=csrf)

    def direct(self, sub: str, other: str) -> str:
        response = self.post(sub, "/direct", {"person_id": self.id(other)})
        assert response.status_code == 200, response.text
        return str(response.json()["id"])

    def group(self, sub: str, *others: str) -> str:
        body = {"name": "Projet Akanda", "people": [self.id(o) for o in others]}
        response = self.post(sub, "/groups", body)
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    def say(self, sub: str, conversation: str, body: str, **more: Any) -> dict[str, Any]:
        response = self.post(sub, f"/conversations/{conversation}/messages", {"body": body, **more})
        assert response.status_code == 201, response.text
        found: dict[str, Any] = response.json()
        return found

    def read(self, sub: str, conversation: str) -> list[dict[str, Any]]:
        response = self.get(sub, f"/conversations/{conversation}/messages")
        assert response.status_code == 200, response.text
        found: list[dict[str, Any]] = response.json()["messages"]
        return found

    def line(self, sub: str, conversation: str) -> dict[str, Any]:
        lines = self.get(sub).json()["conversations"]
        found: dict[str, Any] = next(c for c in lines if c["id"] == conversation)
        return found

    def seen_by(self, sub: str) -> set[str]:
        return {c["id"] for c in self.get(sub).json()["conversations"]}

    def attach(self, sub: str, name: str, data: bytes) -> Any:
        client, csrf = self.team.as_(sub)
        headers = {**csrf, "X-File-Name": quote(name), "Content-Type": "application/octet-stream"}
        return client.post(f"{BASE}/attachments", content=data, headers=headers)


@pytest.fixture
def chat(
    team: Team, app_engine: Engine, store: MemoryFileStore, monkeypatch: pytest.MonkeyPatch
) -> Chat:
    # Tous les tests viennent de la même adresse : chacun part de compteurs vides, sinon un test
    # rapide épuise la limite du suivant.
    for limit in (report_limit, routes.send_limit, routes.search_limit, routes.typing_limit):
        monkeypatch.setattr(limit, "_calls", {})
    return Chat(team, app_engine)


def test_every_route_needs_a_session(client: TestClient, application: Any) -> None:
    from jini.http.route_check import iter_api_routes

    routes = [r for r in iter_api_routes(application) if r.path.startswith(BASE)]
    assert len(routes) > 25
    for route in routes:
        assert route.permission == "messaging.use"
        path = route.path
        while "{" in path:
            path = path[: path.index("{")] + str(uuid.uuid4()) + path[path.index("}") + 1 :]
        for method in route.methods:
            assert client.request(method, path).status_code == 401, route.path


def test_a_person_without_role_has_no_messaging(chat: Chat, create_user: Any) -> None:
    assert chat.get(create_user()).status_code == 403


def test_a_private_conversation_is_closed_to_everyone_else(chat: Chat, team: Team) -> None:
    conversation = chat.direct(team.employee, team.finance)
    assert chat.direct(team.finance, team.employee) == conversation
    first = chat.say(team.employee, conversation, PRIVATE_TEXT)
    file = chat.attach(team.employee, "plan.png", samples.PNG).json()
    chat.say(team.employee, conversation, "", attachments=[file["id"]])
    assert [m["body"] for m in chat.read(team.finance, conversation)] == [PRIVATE_TEXT, ""]

    # Ni le Président, ni un fondateur, par aucun point d'entrée (RG-39).
    own = chat.direct(team.president, team.founder)
    for sub in (team.president, team.founder):
        assert conversation not in chat.seen_by(sub)
        for path in (
            f"/conversations/{conversation}",
            f"/conversations/{conversation}/messages",
            f"/attachments/{file['id']}",
        ):
            assert chat.get(sub, path).status_code == 404, path
        for path, body in (
            (f"/conversations/{conversation}/messages", {"body": "?"}),
            (f"/conversations/{conversation}/read", {"seq": 1}),
            (f"/conversations/{conversation}/typing", None),
            (f"/conversations/{conversation}/state", {"muted": True}),
            (f"/conversations/{conversation}/name", {"name": "?"}),
            (
                f"/conversations/{conversation}/participants",
                {"person_id": chat.id(sub), "share_history": True},
            ),
            (f"/conversations/{conversation}/participants/remove", {"person_id": chat.id(sub)}),
            (f"/messages/{first['id']}/edit", {"body": "?"}),
            (f"/messages/{first['id']}/delete", None),
            (f"/messages/{first['id']}/reaction", {"reaction": "like", "active": True}),
            (f"/messages/{first['id']}/pin", {"pinned": True}),
            (f"/messages/{first['id']}/report", {"reason": "Je veux lire"}),
            (f"/messages/{first['id']}/forward", {"conversation_id": own}),
            (f"/messages/{first['id']}/save", {"saved": True}),
            ("/search", {"query": "mangue", "conversation_id": conversation}),
            # Citer un message d'ailleurs ne le révèle pas.
            (f"/conversations/{own}/messages", {"body": "?", "reply_to": first["id"]}),
        ):
            assert chat.post(sub, path, body).status_code in (403, 404), path
        around = chat.get(sub, f"/conversations/{own}/messages", params={"around": first["id"]})
        assert around.status_code == 404
        assert chat.post(sub, "/search", {"query": "mangue"}).json()["hits"] == []


def test_nothing_is_written_in_clear(
    chat: Chat,
    team: Team,
    migrator_engine: Engine,
    store: MemoryFileStore,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    conversation = chat.direct(team.employee, team.finance)
    file = chat.attach(team.employee, "mangue-4471.png", samples.PNG).json()
    sent = chat.say(team.employee, conversation, PRIVATE_TEXT, attachments=[file["id"]])
    chat.post(team.employee, f"/messages/{sent['id']}/edit", {"body": PRIVATE_TEXT + " !"})
    chat.post(team.finance, f"/messages/{sent['id']}/report", {"reason": "mangue-4471 encore"})
    chat.post(team.finance, "/search", {"query": "mangue-4471"})
    with migrator_engine.connect() as c:
        tables = c.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'jini'")
        ).scalars()
        for table in tables:
            dump = c.execute(text(f'SELECT t::text FROM jini."{table}" t')).scalars()  # noqa: S608
            hexa = b"mangue-4471".hex()
            assert not any("mangue-4471" in row or hexa in row for row in dump), table
    assert "mangue" not in caplog.text
    assert all(b"PNG" not in data for data in store.objects.values())


def test_a_removed_participant_loses_everything_at_once(
    chat: Chat, team: Team, app_engine: Engine
) -> None:
    group = chat.group(team.employee, team.finance, team.president)
    sent = chat.say(team.employee, group, "Budget mangue")
    assert group in chat.seen_by(team.finance)
    out = chat.post(
        team.employee,
        f"/conversations/{group}/participants/remove",
        {"person_id": chat.id(team.finance)},
    )
    assert out.status_code == 200
    assert group not in chat.seen_by(team.finance)
    assert chat.get(team.finance, f"/conversations/{group}/messages").status_code == 404
    assert chat.post(team.finance, "/search", {"query": "mangue"}).json()["hits"] == []
    assert chat.post(team.finance, f"/messages/{sent['id']}/pin", {"pinned": True}).status_code == (
        404
    )
    with Session(app_engine) as db:
        still = service.readers(db, uuid.UUID(group), team.clock.now)
    assert still == {uuid.UUID(chat.id(team.employee)), uuid.UUID(chat.id(team.president))}


@pytest.mark.parametrize("shared", [True, False])
def test_history_is_shared_or_not_with_a_newcomer(chat: Chat, team: Team, shared: bool) -> None:
    group = chat.group(team.employee, team.president)
    old = chat.say(team.employee, group, "Avant la mangue")
    chat.post(team.president, f"/messages/{old['id']}/pin", {"pinned": True})
    add = {"person_id": chat.id(team.finance), "share_history": shared}
    assert chat.post(team.employee, f"/conversations/{group}/participants", add).status_code == 200
    new = chat.say(team.president, group, "Après", reply_to=old["id"])

    seen = chat.read(team.finance, group)
    assert [m["body"] for m in seen] == (["Avant la mangue", "Après"] if shared else ["Après"])
    # Ni par la citation, l'épinglé, la recherche ou le numéro du message.
    assert seen[-1]["reply_to"]["excerpt"] == ("Avant la mangue" if shared else None)
    pinned = chat.get(team.finance, f"/conversations/{group}").json()["pinned"]
    assert bool(pinned) is shared
    hits = chat.post(team.finance, "/search", {"query": "mangue"}).json()["hits"]
    assert bool(hits) is shared
    report = chat.post(team.finance, f"/messages/{old['id']}/report", {"reason": "Curieux"})
    assert (report.status_code == 201) is shared
    assert new["seq"] > old["seq"]
    # Qui n'a pas l'historique ne peut pas l'ouvrir à un autre.
    if not shared:
        chat.post(
            team.finance,
            f"/conversations/{group}/participants",
            {"person_id": chat.id(team.founder), "share_history": True},
        )
        assert "Avant la mangue" not in [m["body"] for m in chat.read(team.founder, group)]


def test_coming_back_does_not_open_what_was_said_meanwhile(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    chat.say(team.employee, group, "Avant")
    path = f"/conversations/{group}/participants"
    person = {"person_id": chat.id(team.finance)}
    # Quitter soi-même, puis être ajouté à nouveau sans l'historique.
    assert chat.post(team.finance, f"{path}/remove", person).status_code == 200
    chat.say(team.employee, group, "Pendant")
    chat.post(team.employee, path, {**person, "share_history": False})
    chat.say(team.employee, group, "Après")
    assert [m["body"] for m in chat.read(team.finance, group)] == ["Après"]
    chat.post(team.employee, f"{path}/remove", person)
    chat.post(team.employee, path, {**person, "share_history": True})
    assert [m["body"] for m in chat.read(team.finance, group)] == ["Avant", "Pendant", "Après"]


def test_an_outside_shareholder_writes_only_to_the_direction(chat: Chat, team: Team) -> None:
    overview = chat.get(team.associate).json()
    assert overview["teams"] == [] and overview["conversations"] == []
    assert not overview["can_create_group"]
    allowed = {p["id"] for p in overview["people"] if p["contact"]}
    assert chat.id(team.employee) not in allowed
    refusal = chat.post(team.associate, "/direct", {"person_id": chat.id(team.employee)})
    assert _code(refusal) == "messaging_refused"
    back = chat.post(team.employee, "/direct", {"person_id": chat.id(team.associate)})
    assert _code(back) == "messaging_refused"
    # Personne inconnue : la même réponse.
    unknown = chat.post(team.associate, "/direct", {"person_id": str(uuid.uuid4())})
    assert unknown.json() == refusal.json()
    assert chat.direct(team.associate, team.president)
    group = {"name": "Associés", "people": [chat.id(team.president)]}
    assert chat.post(team.associate, "/groups", group).status_code == 403
    added = chat.group(team.employee, team.associate)
    chat.say(team.associate, added, "Bonjour à tous")
    invite = {"person_id": chat.id(team.finance), "share_history": True}
    assert (
        chat.post(team.associate, f"/conversations/{added}/participants", invite).status_code == 403
    )


def test_a_shareholder_who_is_also_an_employee_keeps_both(
    chat: Chat, team: Team, assign: Callable[..., None], migrator_engine: Engine
) -> None:
    assign(team.employee, capacity=Capacity.EXTERNAL_SHAREHOLDER)
    overview = chat.get(team.employee).json()
    assert overview["can_create_group"]
    assert [t["kind"] for t in overview["teams"]] == ["company"]
    direct = chat.direct(team.employee, team.finance)
    general = overview["conversations"][0]["id"]
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "UPDATE jini.function_assignments SET ended_at = now() WHERE user_id = "
                "(SELECT id FROM jini.users WHERE idp_subject = :s)"
            ),
            {"s": team.employee},
        )
    team.clock.advance(seconds=5)
    # Il redevient seulement associé : hors des équipes, sans créer de groupe.
    after = chat.get(team.employee).json()
    assert after["teams"] == [] and not after["can_create_group"]
    assert chat.get(team.employee, f"/conversations/{general}/messages").status_code == 404
    # Avec la finance (direction), il peut toujours échanger.
    chat.say(team.employee, direct, "Toujours là")


def test_a_department_channel_belongs_to_its_department(
    chat: Chat, team: Team, migrator_engine: Engine, create_user: Any, assign: Any
) -> None:
    head = create_user()
    assign(head, function=Function.DEPARTMENT_HEAD)
    _department(migrator_engine, team.employee, head)
    mine = next(t for t in chat.get(head).json()["teams"] if t["kind"] == "department")
    assert mine["can_add_channel"]
    channels = {"name": "Livraisons"}
    path = f"/teams/{mine['id']}/channels"
    assert _code(chat.post(team.employee, path, channels)) == "messaging_refused"
    assert _code(chat.post(team.president, path, channels)) == "team_not_found"
    channel = chat.post(head, path, channels).json()["id"]
    assert channel in chat.seen_by(team.employee)
    for sub in (team.president, team.founder, team.associate):
        assert channel not in chat.seen_by(sub)
        assert chat.get(sub, f"/conversations/{channel}/messages").status_code == 404
    sent = chat.say(team.employee, channel, "Trois taxis livrés")
    pin = {"pinned": True}
    assert _code(chat.post(team.employee, f"/messages/{sent['id']}/pin", pin)) == (
        "messaging_refused"
    )
    assert chat.post(head, f"/messages/{sent['id']}/pin", pin).status_code == 200
    # Un nouveau membre voit tout l'historique du canal, sans qu'il compte comme non lu.
    late = create_user()
    assign(late, function=Function.EMPLOYEE)
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "UPDATE jini.function_assignments SET department_id = :d WHERE user_id = "
                "(SELECT id FROM jini.users WHERE idp_subject = :s)"
            ),
            {
                "s": late,
                "d": c.execute(
                    text("SELECT department_id FROM jini.message_teams WHERE id = :t"),
                    {"t": mine["id"]},
                ).scalar_one(),
            },
        )
    assert chat.line(late, channel)["unread"] == 0
    assert [m["body"] for m in chat.read(late, channel)] == ["Trois taxis livrés"]


def test_a_shared_team_is_created_and_managed_by_the_direction(chat: Chat, team: Team) -> None:
    body = {"name": "Lancement", "people": [chat.id(team.employee)]}
    assert _code(chat.post(team.employee, "/teams", body)) == "messaging_refused"
    with_outsider = {"name": "Lancement", "people": [chat.id(team.associate)]}
    assert _code(chat.post(team.president, "/teams", with_outsider)) == "messaging_refused"
    general = chat.post(team.president, "/teams", body).json()["id"]
    assert general in chat.seen_by(team.employee) and general not in chat.seen_by(team.finance)
    shared = next(t for t in chat.get(team.president).json()["teams"] if t["kind"] == "shared")
    assert shared["can_manage"]
    member = {"person_id": chat.id(team.finance)}
    # La finance est de la direction, mais pas membre : l'équipe lui est inconnue.
    assert _code(chat.post(team.finance, f"/teams/{shared['id']}/members", member)) == (
        "team_not_found"
    )
    assert chat.post(team.president, f"/teams/{shared['id']}/members", member).status_code == 200
    assert general in chat.seen_by(team.finance)
    chat.post(team.president, f"/teams/{shared['id']}/members/remove", member)
    assert general not in chat.seen_by(team.finance)


def test_unread_mentions_and_personal_settings(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance, team.president)
    call = f"@{{{chat.id(team.finance)}}} peux-tu regarder ?"
    # Une personne extérieure à la conversation n'est pas mentionnée.
    chat.say(team.employee, group, f"{call} @{{{chat.id(team.founder)}}}")
    last = chat.say(team.employee, group, "Merci")
    line = chat.line(team.finance, group)
    assert (line["unread"], line["mentions"]) == (2, 1)
    assert line["last"]["excerpt"] == "Merci"
    assert chat.line(team.employee, group)["unread"] == 0
    assert chat.line(team.president, group)["mentions"] == 0

    chat.post(team.finance, f"/conversations/{group}/read", {"seq": last["seq"]})
    # Une lecture en retard ne fait pas revenir en arrière.
    chat.post(team.finance, f"/conversations/{group}/read", {"seq": 1})
    assert chat.line(team.finance, group)["unread"] == 0
    for change in ({"muted": True}, {"pinned": True}, {"unread": True}):
        chat.post(team.finance, f"/conversations/{group}/state", change)
    line = chat.line(team.finance, group)
    assert line["muted"] and line["pinned"] and line["marked_unread"]
    other = chat.line(team.president, group)
    assert not (other["muted"] or other["pinned"] or other["marked_unread"])

    # Le compteur du menu : en sourdine, seule une mention compte.
    def waiting(sub: str) -> int:
        return int(chat.get(sub, "/unread").json()["conversations"])

    assert waiting(team.president) == 1 and waiting(team.finance) == 1
    chat.post(team.finance, f"/conversations/{group}/state", {"unread": False})
    chat.say(team.employee, group, "Bonne soirée")
    assert waiting(team.finance) == 0
    chat.say(team.employee, group, call)
    assert waiting(team.finance) == 1


def test_read_receipts_are_reciprocal(chat: Chat, team: Team) -> None:
    conversation = chat.direct(team.employee, team.finance)
    sent = chat.say(team.employee, conversation, "Vu ?")
    chat.post(team.finance, f"/conversations/{conversation}/read", {"seq": sent["seq"]})

    def receipts(sub: str) -> list[int]:
        detail = chat.get(sub, f"/conversations/{conversation}").json()
        return [r["seq"] for r in detail["read_until"]]

    assert receipts(team.employee) == [sent["seq"]]
    chat.post(team.finance, "/preferences", {"read_receipts": False})
    assert receipts(team.employee) == [] and receipts(team.finance) == []


def test_only_the_author_edits_and_deletes(chat: Chat, team: Team) -> None:
    conversation = chat.direct(team.employee, team.president)
    sent = chat.say(team.employee, conversation, "Rendez-vous à 9 h")
    path = f"/messages/{sent['id']}"
    assert chat.post(team.president, f"{path}/edit", {"body": "10 h"}).status_code == 403
    assert chat.post(team.president, f"{path}/delete").status_code == 403
    edited = chat.post(team.employee, f"{path}/edit", {"body": "Rendez-vous à 10 h"}).json()
    assert edited["edited"] and edited["body"] == "Rendez-vous à 10 h"
    file = chat.attach(team.employee, "plan.png", samples.PNG).json()
    with_file = chat.say(team.employee, conversation, "Plan", attachments=[file["id"]])
    answer = chat.say(team.president, conversation, "Reçu", reply_to=with_file["id"])
    assert answer["reply_to"]["excerpt"] == "Plan"
    assert chat.get(team.president, f"/attachments/{file['id']}").content == samples.PNG

    assert chat.post(team.employee, f"/messages/{with_file['id']}/delete").status_code == 200
    gone = next(m for m in chat.read(team.president, conversation) if m["id"] == with_file["id"])
    assert gone["deleted"] and gone["body"] is None and gone["attachments"] == []
    assert chat.read(team.president, conversation)[-1]["reply_to"]["excerpt"] is None
    # Le fichier part avec le message, même pour son auteur.
    for sub in (team.president, team.employee):
        assert chat.get(sub, f"/attachments/{file['id']}").status_code == 404
    again = chat.post(team.employee, f"/messages/{with_file['id']}/edit", {"body": "?"})
    assert _code(again) == "message_deleted"
    react = {"reaction": "like", "active": True}
    assert chat.post(
        team.president, f"/messages/{with_file['id']}/reaction", react
    ).status_code == (409)


def test_reactions(chat: Chat, team: Team) -> None:
    conversation = chat.direct(team.employee, team.president)
    sent = chat.say(team.employee, conversation, "Fait")
    path = f"/messages/{sent['id']}/reaction"
    for active in (True, True, False, True):
        body = {"reaction": "done", "active": active}
        assert chat.post(team.president, path, body).status_code == 200
    found = chat.read(team.employee, conversation)[0]["reactions"]
    assert found == [{"reaction": "done", "people": [chat.id(team.president)]}]
    assert chat.post(team.president, path, {"reaction": "x", "active": True}).status_code == 422


def test_files_follow_the_same_controls_as_receipts(chat: Chat, team: Team) -> None:
    assert _code(chat.attach(team.employee, "a.png", samples.PDF)) == "file_type_mismatch"
    assert _code(chat.attach(team.employee, "a.html", b"<script>")) == "file_type_refused"
    assert _code(chat.attach(team.employee, "a.pdf", b"")) == "file_empty"
    conversation = chat.direct(team.employee, team.president)
    file = chat.attach(team.employee, "note.pdf", samples.PDF).json()
    # Pas encore envoyé : visible de la seule personne qui l'a déposé, et joint par elle seule.
    assert chat.get(team.employee, f"/attachments/{file['id']}").status_code == 200
    assert chat.get(team.president, f"/attachments/{file['id']}").status_code == 404
    stolen = {"body": "", "attachments": [file["id"]]}
    path = f"/conversations/{conversation}/messages"
    assert _code(chat.post(team.president, path, stolen)) == "attachment_not_found"
    assert chat.post(team.employee, path, stolen).status_code == 201
    # Un fichier ne se joint qu'une fois.
    assert _code(chat.post(team.employee, path, stolen)) == "attachment_not_found"
    opened = chat.get(team.president, f"/attachments/{file['id']}")
    assert opened.content == samples.PDF
    assert opened.headers["content-disposition"].startswith("attachment")
    assert _code(chat.post(team.employee, path, {"body": " \n "})) == "message_empty"


def test_text_is_returned_as_typed_without_hidden_characters(chat: Chat, team: Team) -> None:
    conversation = chat.direct(team.employee, team.president)
    sent = chat.say(team.employee, conversation, "<b>non</b> \u202egnp.exe\x00 [a](javascript:x)")
    assert sent["body"] == "<b>non</b> gnp.exe [a](javascript:x)"


def test_search_ignores_accents_and_deleted_messages(chat: Chat, team: Team) -> None:
    conversation = chat.direct(team.employee, team.president)
    kept = chat.say(team.employee, conversation, "La Réunion est décalée")
    dropped = chat.say(team.employee, conversation, "Autre réunion")
    chat.post(team.employee, f"/messages/{dropped['id']}/delete")
    found = chat.post(team.president, "/search", {"query": "REUNION"}).json()
    assert [h["message_id"] for h in found["hits"]] == [kept["id"]] and found["complete"]


def test_pages_go_back_and_forth(chat: Chat, team: Team) -> None:
    conversation = chat.direct(team.employee, team.president)
    sent = [chat.say(team.employee, conversation, f"n{i}") for i in range(60)]
    page = chat.get(team.president, f"/conversations/{conversation}/messages").json()
    assert len(page["messages"]) == 50 and page["has_older"] and not page["has_newer"]
    path = f"/conversations/{conversation}/messages"
    older = chat.get(team.president, path, params={"before": page["messages"][0]["seq"]}).json()
    assert [m["body"] for m in older["messages"]] == [f"n{i}" for i in range(10)]
    assert not older["has_older"] and older["has_newer"]
    around = chat.get(team.president, path, params={"around": sent[5]["id"]}).json()
    assert sent[5]["id"] in [m["id"] for m in around["messages"]] and around["has_newer"]
    after = chat.get(team.president, path, params={"after": sent[58]["seq"]}).json()
    assert [m["body"] for m in after["messages"]] == ["n59"]


# --- Effacement ---


def _stored(engine: Engine, message: str) -> tuple[bool, int, int]:
    """Texte présent, versions encore lisibles, fichiers encore lisibles."""
    with engine.connect() as c:
        return tuple(  # type: ignore[return-value]
            c.execute(
                text(
                    "SELECT body IS NOT NULL, (SELECT count(body) FROM jini.message_versions "
                    "WHERE message_id = m.id), (SELECT count(file_key) FROM "
                    "jini.message_attachments WHERE message_id = m.id) "
                    "FROM jini.messages m WHERE id = :m"
                ),
                {"m": message},
            ).one()
        )


def test_deleted_content_is_really_erased_after_30_days(
    chat: Chat, team: Team, purge_engine: Engine, migrator_engine: Engine, settings: Settings
) -> None:
    conversation = chat.direct(team.employee, team.president)
    file = chat.attach(team.employee, "plan.png", samples.PNG).json()
    gone = chat.say(team.employee, conversation, "À effacer", attachments=[file["id"]])["id"]
    chat.post(team.employee, f"/messages/{gone}/edit", {"body": "À effacer vite"})
    kept = chat.say(team.employee, conversation, "À garder")["id"]
    chat.post(team.employee, f"/messages/{kept}/edit", {"body": "À garder longtemps"})
    chat.post(team.employee, f"/messages/{gone}/delete")
    unsent = chat.attach(team.employee, "oubli.png", samples.PNG).json()["id"]
    start = team.clock.now

    purge(purge_engine, settings, start + timedelta(days=29))
    assert _stored(migrator_engine, gone) == (True, 1, 1)
    purge(purge_engine, settings, start + timedelta(days=31))
    assert _stored(migrator_engine, gone) == (False, 0, 0)
    # Un message gardé garde son texte ; seule sa version corrigée disparaît. Aucune ligne ne part.
    assert _stored(migrator_engine, kept) == (True, 0, 0)
    with migrator_engine.connect() as c:
        left = c.execute(
            text("SELECT file_key FROM jini.message_attachments WHERE id = :i"), {"i": unsent}
        ).scalar_one()
    assert left is None
    assert [m["body"] for m in chat.read(team.president, conversation)] == [
        None,
        "À garder longtemps",
    ]


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM jini.messages",
        "UPDATE jini.messages SET body = NULL, erased_at = now()",
        "UPDATE jini.messages SET author_id = author_id",
        "UPDATE jini.messages SET conversation_id = conversation_id",
        "UPDATE jini.message_versions SET body = body",
        "UPDATE jini.conversation_participants SET hidden_until = 0",
        "UPDATE jini.message_reports SET reason = reason",
        "UPDATE jini.messages SET card_id = card_id",
        "UPDATE jini.messages SET forwarded_from = id",
        "UPDATE jini.messages SET priority = 'urgent'",
        "DELETE FROM jini.saved_messages",
        "DELETE FROM jini.message_report_items",
        "INSERT INTO jini.message_reactions SELECT id, author_id, 'x' FROM jini.messages",
    ],
)
def test_the_application_role_cannot_rewrite_history(
    chat: Chat, team: Team, app_engine: Engine, statement: str
) -> None:
    chat.say(team.employee, chat.direct(team.employee, team.president), "Preuve")
    with pytest.raises(DBAPIError), app_engine.begin() as c:
        c.execute(text(statement))


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM jini.messages",
        "UPDATE jini.messages SET deleted_at = now()",
        "UPDATE jini.messaging_preferences SET read_receipts = false",
        "SELECT * FROM jini.saved_messages",
        "INSERT INTO jini.message_mentions SELECT id, author_id FROM jini.messages",
    ],
)
def test_the_purge_role_only_empties(purge_engine: Engine, statement: str) -> None:
    with pytest.raises(DBAPIError), purge_engine.begin() as c:
        c.execute(text(statement))


# --- Signalement ---


def test_a_report_goes_to_the_president_with_its_neighbours_only(
    chat: Chat,
    team: Team,
    purge_engine: Engine,
    migrator_engine: Engine,
    settings: Settings,
) -> None:
    group = chat.group(team.employee, team.finance)
    lines = [chat.say(team.finance, group, f"ligne {i}") for i in range(20)]
    target = lines[10]["id"]
    own = chat.post(team.finance, f"/messages/{target}/report", {"reason": "Moi-même"})
    assert _code(own) == "messaging_refused"
    sent = chat.post(team.employee, f"/messages/{target}/report", {"reason": "Menace"})
    assert sent.status_code == 201 and sent.json() == {"handled": True}
    twice = chat.post(team.employee, f"/messages/{target}/report", {"reason": "Menace"})
    assert _code(twice) == "already_reported"
    chat.post(team.finance, f"/messages/{target}/delete")

    assert chat.get(team.president).json()["reports_to_handle"] == 1
    report = chat.get(team.president, "/reports").json()["reports"][0]["id"]
    for sub in (team.founder, team.finance, team.employee, team.associate):
        assert chat.get(sub, "/reports").json()["reports"] == []
        assert chat.get(sub, f"/reports/{report}").status_code == 404
        assert chat.post(sub, f"/reports/{report}/close", {"reason": "Classé"}).status_code == 404
    seen = chat.get(team.president, f"/reports/{report}").json()
    assert seen["reason"] == "Menace"
    # Supprimé par son auteur entre-temps : toujours lisible par qui traite.
    assert [m["body"] for m in seen["messages"]] == [f"ligne {i}" for i in range(5, 16)]
    assert [m["body"] for m in seen["messages"] if m["reported"]] == ["ligne 10"]
    # Le signalement n'ouvre pas la conversation.
    assert chat.get(team.president, f"/conversations/{group}/messages").status_code == 404

    later = team.clock.now + timedelta(days=40)
    purge(purge_engine, settings, later)
    assert _stored(migrator_engine, target)[0]
    closed = chat.post(team.president, f"/reports/{report}/close", {"reason": "Rappel à l'ordre"})
    assert closed.status_code == 200
    assert _code(chat.post(team.president, f"/reports/{report}/close", {"reason": "Bis"})) == (
        "report_closed"
    )
    purge(purge_engine, settings, later)
    assert not _stored(migrator_engine, target)[0]
    with migrator_engine.connect() as c:
        actions = c.execute(
            text("SELECT action FROM jini.audit_events WHERE resource_id = :r ORDER BY action"),
            {"r": report},
        ).scalars()
        assert list(actions) == [
            "message_report.closed",
            "message_report.created",
            "message_report.read",
        ]


def test_the_author_cannot_rewrite_what_was_reported(
    chat: Chat,
    team: Team,
    purge_engine: Engine,
    settings: Settings,
) -> None:
    conversation = chat.direct(team.finance, team.employee)
    file = chat.attach(team.finance, "capture.png", samples.PNG).json()["id"]
    sent = chat.say(team.finance, conversation, "Avant", attachments=[file])
    path = f"/messages/{sent['id']}"
    chat.post(team.finance, f"{path}/edit", {"body": "Menace"})
    assert chat.get(team.president, f"/attachments/{file}").status_code == 404
    team.clock.advance(seconds=5)
    chat.post(team.employee, f"{path}/report", {"reason": "Menace"})
    team.clock.advance(seconds=5)
    chat.post(team.finance, f"{path}/edit", {"body": "Bonne journée"})
    chat.post(team.finance, f"{path}/edit", {"body": "Bon week-end"})
    chat.post(team.finance, f"{path}/delete")
    purge(purge_engine, settings, team.clock.now + timedelta(days=40))

    report = chat.get(team.president, "/reports").json()["reports"][0]["id"]
    seen = chat.get(team.president, f"/reports/{report}").json()["messages"]
    assert [m["body"] for m in seen] == ["Menace"]
    assert [f["name"] for f in seen[0]["attachments"]] == ["capture.png"]
    # Le fichier signalé s'ouvre pour qui traite, et pour personne d'autre.
    assert chat.get(team.president, f"/attachments/{file}").content == samples.PNG
    for sub in (team.founder, team.employee, team.finance):
        assert chat.get(sub, f"/attachments/{file}").status_code == 404

    chat.post(team.president, f"/reports/{report}/close", {"reason": "Rappel à l'ordre"})
    purge(purge_engine, settings, team.clock.now + timedelta(days=40))
    closed = chat.get(team.president, f"/reports/{report}").json()["messages"]
    assert closed[0]["body"] is None and closed[0]["attachments"] == []
    assert chat.get(team.president, f"/attachments/{file}").status_code == 404


def test_a_report_about_the_president_goes_to_a_founder(chat: Chat, team: Team) -> None:
    conversation = chat.direct(team.employee, team.president)
    sent = chat.say(team.president, conversation, "Propos déplacés")
    chat.post(team.employee, f"/messages/{sent['id']}/report", {"reason": "Déplacé"})
    assert chat.get(team.president, "/reports").json()["reports"] == []
    assert len(chat.get(team.founder, "/reports").json()["reports"]) == 1


def test_a_report_nobody_can_handle_is_said_to_be_blocked(chat: Chat, team: Team) -> None:
    conversation = chat.direct(team.founder, team.president)
    sent = chat.say(team.president, conversation, "Propos déplacés")
    answer = chat.post(team.founder, f"/messages/{sent['id']}/report", {"reason": "Déplacé"})
    assert answer.json() == {"handled": False}


# --- Temps réel ---


def test_the_listener_uses_the_channel_of_the_service() -> None:
    assert f"LISTEN {service.CHANNEL}" == LISTEN


@pytest.fixture
def hub(app_engine: Engine, team: Team) -> Iterator[Hub]:
    center = Hub(app_engine, team.clock)
    yield center
    center.stop()


async def _next(stream: Any) -> dict[str, Any]:
    while True:
        event = await asyncio.wait_for(stream.events.get(), 10)
        found: dict[str, Any] = json.loads(event)
        if found["kind"] not in ("resync", "presence"):
            return found


def test_events_reach_participants_only_and_carry_no_text(chat: Chat, team: Team, hub: Hub) -> None:
    group = chat.group(team.employee, team.finance, team.president)

    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        streams = {
            sub: hub.open(uuid.UUID(chat.id(sub)), loop)
            for sub in (team.finance, team.president, team.founder)
        }
        await asyncio.sleep(1)  # l'écoute de PostgreSQL démarre
        await asyncio.to_thread(chat.say, team.employee, group, PRIVATE_TEXT)
        event = await _next(streams[team.finance])
        assert event == {
            "kind": "message",
            "conversation": group,
            "by": chat.id(team.employee),
        }
        assert (await _next(streams[team.president]))["kind"] == "message"

        # Retirée, connexion ouverte : seulement « relisez votre liste », puis plus rien.
        await asyncio.to_thread(
            chat.post,
            team.employee,
            f"/conversations/{group}/participants/remove",
            {"person_id": chat.id(team.finance)},
        )
        assert (await _next(streams[team.president]))["kind"] == "conversation"
        await asyncio.to_thread(chat.say, team.employee, group, "Sans la finance")
        assert (await _next(streams[team.president]))["kind"] == "message"
        await asyncio.sleep(0.2)
        left = []
        for sub in (team.finance, team.founder):
            stream = streams[sub]
            assert stream is not None
            while not stream.events.empty():
                left.append(json.loads(stream.events.get_nowait())["kind"])
        assert set(left) <= {"resync", "presence"} and "resync" in left

    asyncio.run(scenario())


def test_presence_is_kept_in_memory_and_streams_are_limited(chat: Chat, hub: Hub) -> None:
    async def scenario() -> None:
        loop, person = asyncio.get_running_loop(), uuid.uuid4()
        streams = [hub.open(person, loop) for _ in range(9)]
        assert streams[-1] is None and hub.online() == {person}
        for stream in streams[:-1]:
            assert stream is not None
            hub.close(stream)
        assert hub.online() == frozenset()

    asyncio.run(scenario())


def test_a_late_reader_is_told_to_reload_rather_than_filling_memory() -> None:
    from jini.messaging.realtime import MAX_WAITING_EVENTS, Stream

    async def scenario() -> None:
        stream = Stream(uuid.uuid4(), asyncio.get_running_loop())
        for _ in range(MAX_WAITING_EVENTS + 1):
            stream.push("{}")
        await asyncio.sleep(0)
        assert stream.events.qsize() == 1 and stream.events.get_nowait() == RESYNC

    asyncio.run(scenario())


def test_presence_shows_only_people_one_may_write_to(
    chat: Chat, team: Team, application: Any
) -> None:
    class Online:
        def online(self) -> frozenset[uuid.UUID]:
            return frozenset(
                uuid.UUID(chat.id(s)) for s in (team.employee, team.president, team.associate)
            )

        def stop(self) -> None: ...

    application.state.messaging_hub = Online()
    seen = chat.get(team.associate, "/presence").json()["online"]
    assert seen == [chat.id(team.president)]


def _request(application: Any) -> Any:
    class Request:
        app = application

    return Request()


def test_the_page_alone_does_not_keep_the_session_open(
    chat: Chat, team: Team, application: Any, migrator_engine: Engine, settings: Settings
) -> None:
    client, _ = team.as_(team.employee)
    with migrator_engine.connect() as c:
        session = c.execute(
            text("SELECT id FROM jini.sessions WHERE user_id = :u"), {"u": chat.id(team.employee)}
        ).scalar_one()
    passive = {"X-Jini-Passive": "1"}
    assert _still_allowed(_request(application), session)
    team.clock.advance(minutes=settings.session_idle_minutes - 1)
    assert client.get(BASE, headers=passive).status_code == 200
    team.clock.advance(minutes=2)
    # Le flux ouvert se ferme aussi, et la page doit se reconnecter.
    assert not _still_allowed(_request(application), session)
    assert client.get(BASE, headers=passive).status_code == 401


def test_an_open_stream_stops_with_the_last_role(
    chat: Chat, team: Team, application: Any, migrator_engine: Engine
) -> None:
    team.as_(team.employee)
    with migrator_engine.begin() as c:
        session = c.execute(
            text("SELECT id FROM jini.sessions WHERE user_id = :u"), {"u": chat.id(team.employee)}
        ).scalar_one()
        c.execute(
            text("UPDATE jini.function_assignments SET ended_at = now() WHERE user_id = :u"),
            {"u": chat.id(team.employee)},
        )
    team.clock.advance(seconds=5)
    assert not _still_allowed(_request(application), session)


# --- Notifications ---


def test_notifications_reach_the_right_devices(
    chat: Chat, team: Team, application: Any, app_engine: Engine, settings: Settings
) -> None:
    raw = push.b64(
        ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32)
    )
    pushing = application.state.settings.model_copy(
        update={"push_vapid_private_key": SecretStr(raw)}
    )
    device = {
        "public_key": push.b64(
            ec.generate_private_key(ec.SECP256R1())
            .public_key()
            .public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        ),
        "auth_secret": push.b64(b"0" * 16),
    }

    def endpoint(sub: str) -> str:
        return f"https://fcm.googleapis.com/fcm/send/{chat.id(sub)}"

    register = {"endpoint": endpoint(team.finance), **device}
    assert _code(chat.post(team.finance, "/devices", register)) == "push_unavailable"
    application.state.settings = pushing
    inside = {"endpoint": "https://db:5432/", **device}
    assert _code(chat.post(team.finance, "/devices", inside)) == "device_refused"
    for sub in (team.finance, team.president, team.employee, team.founder):
        body = {"endpoint": endpoint(sub), **device}
        assert chat.post(sub, "/devices", body).status_code == 200

    called: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        called.append(str(request.url))
        assert PRIVATE_TEXT.encode() not in request.content
        gone = str(request.url) == endpoint(team.president)
        return httpx.Response(410 if gone else 201)

    def notify(message: str) -> set[str]:
        called.clear()
        push.send_message(
            app_engine,
            pushing,
            uuid.UUID(message),
            title="Awa",
            preview=PRIVATE_TEXT,
            at=team.clock.now,
            transport=httpx.MockTransport(answer),
        )
        return set(called)

    # L'envoi automatique ne doit joindre personne pendant ce test.
    application.state.settings = pushing.model_copy(update={"push_vapid_private_key": None})
    group = chat.group(team.employee, team.finance, team.president)
    first = chat.say(team.employee, group, PRIVATE_TEXT)["id"]
    assert notify(first) == {endpoint(team.finance), endpoint(team.president)}
    # Appareil disparu : oublié. Conversation en sourdine : silence.
    assert notify(first) == {endpoint(team.finance)}
    chat.post(team.finance, f"/conversations/{group}/state", {"muted": True})
    assert notify(first) == set()
    # Canal : seulement la personne mentionnée.
    general = next(
        c["id"] for c in chat.get(team.employee).json()["conversations"] if c["kind"] == "channel"
    )
    assert notify(chat.say(team.employee, general, "Bonjour à tous")["id"]) == set()
    call = f"@{{{chat.id(team.finance)}}} bonjour"
    assert notify(chat.say(team.employee, general, call)["id"]) == {endpoint(team.finance)}
    # Le compte d'un autre n'oublie pas mon appareil.
    chat.post(team.employee, "/devices/remove", {"endpoint": endpoint(team.finance)})
    assert notify(chat.say(team.employee, general, call)["id"]) == {endpoint(team.finance)}
    chat.post(team.finance, "/devices/remove", {"endpoint": endpoint(team.finance)})
    assert notify(chat.say(team.employee, general, call)["id"]) == set()
