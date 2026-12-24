"""Bandeaux de la messagerie (RG-55, ADR-0060, #242). Noms inventés."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from jini.messaging import push
from jini.messaging.models import Message

from .capital_support import Team, _code
from .test_messaging import Chat
from .test_messaging import chat as chat
from .test_messaging import shares as shares
from .test_messaging_teams import _create
from .test_vault import store as store

TEXT = "Réunion vendredi à 10 h"


def _publish(chat: Chat, sub: str, conversation: str, body: str = TEXT) -> Any:
    return chat.post(sub, f"/conversations/{conversation}/banner", {"body": body})


def _top(chat: Chat, sub: str, conversation: str) -> dict[str, Any] | None:
    found: dict[str, Any] | None = chat.get(sub, f"/conversations/{conversation}").json()["banner"]
    return found


def _refusal(response: Any) -> tuple[int, str]:
    return response.status_code, _code(response)


def test_only_owners_publish_in_a_channel(chat: Chat, team: Team) -> None:
    channel = str(_create(chat, team.employee, team.finance)["general"])
    assert _publish(chat, team.finance, channel).status_code == 403
    # Hors de l'équipe : comme un canal qui n'existe pas.
    assert _publish(chat, team.president, channel).status_code == 404
    sent = _publish(chat, team.employee, channel)
    assert sent.status_code == 201, sent.text
    assert (sent.json()["banner"], sent.json()["pinned"]) == (True, True)

    seen = chat.get(team.finance, f"/conversations/{channel}").json()
    assert (seen["banner"]["body"], seen["can_banner"]) == (TEXT, False)
    assert seen["can_remove_banner"] is False
    mine = chat.get(team.employee, f"/conversations/{channel}").json()
    assert (mine["can_banner"], mine["can_remove_banner"]) == (True, True)
    path = f"/messages/{sent.json()['id']}/banner/remove"
    assert chat.post(team.finance, path).status_code == 403
    assert chat.post(team.president, path).status_code == 404
    assert chat.post(team.employee, path).status_code == 200


def test_every_member_publishes_in_a_group_and_nobody_in_a_direct(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    direct = chat.direct(team.employee, team.finance)
    banner = _publish(chat, team.finance, group).json()["id"]
    assert _publish(chat, team.employee, direct).status_code == 403
    assert chat.get(team.employee, f"/conversations/{direct}").json()["can_banner"] is False
    # Dans un groupe, seul son auteur le retire ; ne plus l'épingler serait un détour.
    for action, body in (("banner/remove", None), ("pin", {"pinned": False})):
        path = f"/messages/{banner}/{action}"
        assert chat.post(team.employee, path, body).status_code == 403
    assert chat.post(team.finance, f"/messages/{banner}/pin", {"pinned": False}).status_code == 200
    assert _top(chat, team.employee, group) is None


def test_a_new_banner_replaces_the_one_before(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    first = _publish(chat, team.employee, group).json()["id"]
    team.clock.now += timedelta(minutes=1)
    second = _publish(chat, team.finance, group, "Bureau fermé lundi").json()["id"]
    top = _top(chat, team.employee, group)
    assert top is not None and top["id"] == second
    # L'ancien reste dans la discussion, montré comme un bandeau, et parmi les épinglés.
    assert [m["banner"] for m in chat.read(team.employee, group)] == [True, True]
    pinned = chat.get(team.employee, f"/conversations/{group}").json()["pinned"]
    assert [m["id"] for m in pinned] == [second, first]
    # Retiré, supprimé : plus rien en haut, et le précédent ne revient pas.
    chat.post(team.finance, f"/messages/{second}/banner/remove")
    assert _top(chat, team.employee, group) is None
    third = _publish(chat, team.employee, group).json()["id"]
    chat.post(team.employee, f"/messages/{third}/delete")
    assert _top(chat, team.finance, group) is None


@pytest.mark.parametrize(
    ("body", "code"), [("", "message_empty"), (" \n ", "message_empty"), ("x" * 281, "too_long")]
)
def test_a_banner_is_short(chat: Chat, team: Team, body: str, code: str) -> None:
    group = chat.group(team.employee, team.finance)
    status, found = _refusal(_publish(chat, team.employee, group, body))
    assert status == 422 and found.endswith(code)
    banner = _publish(chat, team.employee, group, "x" * 280).json()["id"]
    longer = chat.post(team.employee, f"/messages/{banner}/edit", {"body": "x" * 281})
    assert _refusal(longer) == (422, "banner_too_long")


def test_a_banner_tells_everyone_like_a_mention(
    chat: Chat, team: Team, app_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    titles: list[str] = []
    monkeypatch.setattr(push, "send_message", lambda *_, **kw: titles.append(kw["title"]))
    channel = str(_create(chat, team.employee, team.finance, team.president)["general"])
    banner = _publish(chat, team.employee, channel).json()["id"]
    assert titles[0].startswith("Bandeau · ")
    with Session(app_engine) as db:
        row = db.get_one(Message, uuid.UUID(banner))
        told = push.recipients(db, row, team.clock.now)
    assert told == {uuid.UUID(chat.id(team.finance)), uuid.UUID(chat.id(team.president))}
    # Une seule ligne d'activité, et non une de plus parmi les messages épinglés.
    kinds = [i["kind"] for i in chat.get(team.finance, "/activity").json()["items"]]
    assert kinds == ["banner", "added"]


def test_a_newcomer_without_the_history_does_not_see_it(chat: Chat, team: Team) -> None:
    group = chat.group(team.employee, team.finance)
    _publish(chat, team.employee, group)
    body = {"person_id": chat.id(team.president), "share_history": False}
    assert chat.post(team.employee, f"/conversations/{group}/participants", body).status_code == 200
    assert _top(chat, team.president, group) is None


def test_two_banners_at_once_leave_one(chat: Chat, team: Team, app_engine: Engine) -> None:
    group = chat.group(team.employee, team.finance)
    with ThreadPoolExecutor(2) as pool:
        for _ in range(5):
            sent = [
                pool.submit(_publish, chat, sub, group) for sub in (team.employee, team.finance)
            ]
            assert [s.result().status_code for s in sent] == [201, 201]
    with app_engine.connect() as c:
        states = c.execute(
            text("SELECT banner FROM jini.messages WHERE conversation_id = :c ORDER BY banner"),
            {"c": group},
        ).scalars()
        assert list(states) == ["past"] * 9 + ["shown"]


def test_a_closed_channel_keeps_its_banner_as_it_is(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.finance)
    banner = _publish(chat, team.employee, mine["general"]).json()["id"]
    assert chat.post(team.employee, f"/teams/{mine['id']}/closed", {"closed": True}).is_success
    assert not chat.post(team.employee, f"/messages/{banner}/banner/remove").is_success
    assert not _publish(chat, team.employee, mine["general"]).is_success
    top = _top(chat, team.finance, mine["general"])
    assert top is not None and top["id"] == banner
