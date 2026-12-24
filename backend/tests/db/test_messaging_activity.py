"""Messagerie, étape F3 (#210) : fil d'activité déduit, carte de profil, fichiers d'une
conversation. Noms inventés."""

from typing import Any

import file_samples as samples
import pytest
from sqlalchemy import Engine

from .capital_support import Team
from .test_files import store as store
from .test_messaging import Chat
from .test_messaging import chat as chat
from .test_messaging import shares as shares
from .test_messaging_groups import _extend, _named
from .test_messaging_teams import HIDDEN_NAME, _channel, _create, _member


def _feed(chat: Chat, sub: str) -> list[dict[str, Any]]:
    response = chat.get(sub, "/activity")
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()["items"]
    return found


def _kinds(chat: Chat, sub: str) -> list[str]:
    return [item["kind"] for item in _feed(chat, sub)]


def _react(chat: Chat, sub: str, message: str, active: bool = True) -> None:
    body = {"reaction": "like", "active": active}
    assert chat.post(sub, f"/messages/{message}/reaction", body).status_code == 200


def test_the_feed_tells_what_concerns_me(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance, team.founder)
    finance = chat.id(team.finance)
    assert _kinds(chat, team.finance) == ["added"]
    steps: list[tuple[str, dict[str, Any]]] = []
    mine = chat.say(team.finance, group, "Le devis est prêt")
    for kind, body, more in (
        ("mention", f"@{{{finance}}} merci", {}),
        ("everyone", "@{all} réunion", {}),
        ("reply", "Parfait", {"reply_to": mine["id"]}),
        ("important", "À lire", {"priority": "important"}),
        # Une seule ligne par message, pour sa raison la plus directe.
        ("mention", f"@{{{finance}}} @{{all}}", {"priority": "urgent"}),
    ):
        team.clock.advance(seconds=1)
        steps.append((kind, chat.say(team.employee, group, body, **more)))
    team.clock.advance(seconds=1)
    chat.say(team.employee, group, "Rien de particulier")
    _react(chat, team.employee, mine["id"])
    team.clock.advance(seconds=1)
    chat.post(team.employee, f"/messages/{mine['id']}/pin", {"pinned": True})
    feed = _feed(chat, team.finance)
    assert [i["kind"] for i in feed] == [
        "pinned",
        "reaction",
        *(k for k, _ in reversed(steps)),
        "added",
    ]
    assert [i["message_id"] for i in feed[2:-1]] == [m["id"] for _, m in reversed(steps)]
    assert feed[1]["reaction"] == "like" and feed[1]["excerpt"] == "Le devis est prêt"
    # Ce que je fais moi-même n'y est pas.
    assert "reaction" not in _kinds(chat, team.employee)
    _react(chat, team.employee, mine["id"], active=False)
    assert "reaction" not in _kinds(chat, team.finance)


def test_reading_the_feed_moves_a_mark_that_never_goes_back(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    assert chat.get(team.finance).json()["activity"] == 1
    before = team.clock()
    team.clock.advance(seconds=1)
    chat.say(team.employee, group, "@{all} bonjour")
    seen = _feed(chat, team.finance)[0]["at"]
    chat.post(team.finance, "/activity/read", {"until": seen})
    assert chat.get(team.finance).json()["activity"] == 0
    chat.post(team.finance, "/activity/read", {"until": before.isoformat()})
    assert not any(i["unread"] for i in _feed(chat, team.finance))
    # Un repère dans l'avenir ne cache pas ce qui suivra.
    chat.post(team.finance, "/activity/read", {"until": "2099-01-01T00:00:00Z"})
    team.clock.advance(seconds=1)
    chat.say(team.employee, group, "@{all} encore")
    assert chat.get(team.finance).json()["activity"] == 1


def test_what_is_read_in_its_conversation_is_read_in_the_feed(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    said = chat.say(team.employee, group, "@{all} bonjour")
    assert chat.get(team.finance).json()["activity"] == 2
    chat.post(team.finance, f"/conversations/{group}/read", {"seq": said["seq"]})
    assert [(i["kind"], i["unread"]) for i in _feed(chat, team.finance)] == [
        ("everyone", False),
        ("added", True),
    ]
    # Dans un canal, la réponse se lit dans son fil, pas avec le canal.
    general = _create(chat, team.employee, team.finance)["general"]
    post = chat.say(team.finance, general, "Quel jour ?")
    answer = chat.say(team.employee, general, "Lundi", thread_id=post["id"])
    after = chat.say(team.employee, general, "Autre sujet")
    chat.post(team.finance, f"/conversations/{general}/read", {"seq": after["seq"]})
    assert _feed(chat, team.finance)[0]["unread"]
    body = {"seq": answer["seq"], "thread_id": post["id"]}
    chat.post(team.finance, f"/conversations/{general}/read", body)
    assert not _feed(chat, team.finance)[0]["unread"]


def test_the_feed_follows_the_rights_of_today(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    called = chat.say(team.employee, group, "@{all} code 4471")
    gone = chat.say(team.employee, group, "@{all} erreur")
    chat.post(team.employee, f"/messages/{gone['id']}/delete")
    assert [i["message_id"] for i in _feed(chat, team.finance)][:-1] == [called["id"]]
    chat.post(
        team.employee, f"/conversations/{group}/participants/remove", _member(chat, team.finance)
    )
    assert _feed(chat, team.finance) == []
    # Revenue sans l'historique : rien d'avant.
    back = {**_member(chat, team.finance), "share_history": False}
    chat.post(team.employee, f"/conversations/{group}/participants", back)
    assert _kinds(chat, team.finance) == ["added"]
    team.clock.advance(days=31)
    team.clients.clear()  # La session d'il y a un mois est finie.
    assert _feed(chat, team.finance) == []


def test_a_hidden_channel_only_tells_what_is_for_me(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.finance)
    general = mine["general"]
    chat.post(team.finance, f"/conversations/{general}/state", {"hidden": True})
    chat.say(team.employee, general, "@{channel} bonjour", priority="important")
    assert _kinds(chat, team.finance) == ["added"]
    chat.say(team.employee, general, f"@{{{chat.id(team.finance)}}} bonjour")
    assert "mention" in _kinds(chat, team.finance)


def test_a_shared_history_is_told_to_the_other_person(chat: Chat, team: Team) -> None:
    direct = chat.direct(team.employee, team.finance)
    chat.say(team.employee, direct, "Entre nous")
    assert _kinds(chat, team.finance) == []
    _extend(chat, team.employee, direct, team.founder, share=True)
    assert [i["shared_history"] for i in _feed(chat, team.finance)] == [True]
    assert [i["shared_history"] for i in _feed(chat, team.founder)] == [False]


def test_the_profile_card_says_no_more_than_the_directory(
    chat: Chat, team: Team, migrator_engine: Engine, assign: Any
) -> None:
    from jini.identity.roles import Function

    from .test_partners import _department

    for sub in (team.employee, team.finance, team.founder, team.president, team.associate):
        _named(migrator_engine, chat.id(sub), "Prénom")
    assign(team.founder, function=Function.DEPARTMENT_HEAD)
    _department(migrator_engine, team.employee, team.founder)
    mine = _create(chat, team.finance, team.employee, team.president)
    both = _channel(chat, team.finance, mine["id"], team.employee)
    without_me = _channel(chat, team.finance, mine["id"], team.president, name="Autre")
    group = chat.group(team.employee, team.finance)
    alone = chat.group(team.employee, team.founder)

    path = f"/people/{chat.id(team.finance)}/card"
    shown = chat.get(team.employee, path).json()
    assert set(shown) == {"id", "functions", "manager", "can_write", "common", "teams"}
    assert set(shown["common"]) == {both, group}
    assert mine["id"] in shown["teams"] and shown["can_write"]
    text = chat.get(team.employee, path).text
    assert without_me not in text and alone not in text and HIDDEN_NAME not in text
    employee = chat.get(team.finance, f"/people/{chat.id(team.employee)}/card").json()
    assert employee["manager"] == chat.id(team.founder)
    assert employee["functions"][0]["function"] == "employee"
    outside = chat.get(team.associate, f"/people/{chat.id(team.employee)}/card").json()
    assert not outside["can_write"] and outside["common"] == [] and outside["teams"] == []
    unknown = "/people/00000000-0000-4000-8000-000000000000/card"
    assert chat.get(team.employee, unknown).status_code == 404


def test_a_file_is_seen_exactly_like_its_message(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)

    def send(name: str, data: bytes) -> str:
        attached = chat.attach(team.employee, name, data).json()["id"]
        return str(chat.say(team.employee, group, "", attachments=[attached])["id"])

    def listed(sub: str) -> list[str]:
        response = chat.get(sub, f"/conversations/{group}/files")
        assert response.status_code == 200, response.text
        return [f["name"] for f in response.json()["files"]]

    send("devis.pdf", samples.PDF)
    late = {**_member(chat, team.founder), "share_history": False}
    chat.post(team.employee, f"/conversations/{group}/participants", late)
    photo = send("photo.png", samples.PNG)
    assert listed(team.finance) == ["photo.png", "devis.pdf"]
    assert listed(team.founder) == ["photo.png"]
    assert chat.get(team.president, f"/conversations/{group}/files").status_code == 404
    chat.post(team.employee, f"/messages/{photo}/delete")
    assert listed(team.finance) == ["devis.pdf"] and listed(team.founder) == []


def test_files_come_page_by_page(chat: Chat, team: Team, monkeypatch: pytest.MonkeyPatch) -> None:
    from jini.messaging import profile_routes

    monkeypatch.setattr(profile_routes, "FILES_SHOWN", 3)
    group = chat.group(team.employee, team.finance)
    path = f"/conversations/{group}/files"
    for batch in (("a.pdf",), ("b.pdf", "c.pdf"), ("d.pdf", "e.pdf")):
        ids = [chat.attach(team.employee, n, samples.PDF).json()["id"] for n in batch]
        chat.say(team.employee, group, "", attachments=ids)
    first = chat.get(team.finance, path).json()
    assert first["has_older"]
    # Les fichiers d'un même message restent ensemble.
    assert {f["name"] for f in first["files"]} == {"d.pdf", "e.pdf"}
    rest = chat.get(team.finance, path, params={"before": first["files"][-1]["seq"]}).json()
    assert {f["name"] for f in rest["files"]} == {"a.pdf", "b.pdf", "c.pdf"}
    assert not rest["has_older"]
