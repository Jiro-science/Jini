"""Gestes opposés au même instant (demandé par le porteur le 24/12/2026) : deux personnes tranchent
la même chose en sens contraire. Un seul geste l'emporte, et la trace ne dit que celui-là."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import Engine, text

from jini.files.storage import MemoryFileStore

from .capital_support import Team, together
from .test_expenses import Office, office  # noqa: F401 (décor partagé)
from .test_messaging import Chat, chat, store  # noqa: F401 (décor partagé)
from .test_signatures import _send, _sender

ROUNDS = 6  # une course ne se voit pas à chaque essai


def _against(*calls: Callable[[], Any]) -> list[Any]:
    with ThreadPoolExecutor(len(calls)) as pool:
        return [f.result() for f in [pool.submit(call) for call in calls]]


def _one_wins(answers: list[Any]) -> None:
    codes = [a.status_code for a in answers]
    assert sum(c < 300 for c in codes) == 1, [a.text for a in answers]
    assert all(c < 500 for c in codes), [a.text for a in answers]


def test_an_expense_is_approved_or_refused_never_both(office: Office) -> None:  # noqa: F811
    team = office.team
    for _ in range(ROUNDS):
        expense = str(office.submit(team.employee).json()["id"])
        answers = _against(
            lambda e=expense: office.act(office.head, e, "approve"),
            lambda e=expense: office.act(office.head, e, "reject", "Trop cher"),
            lambda e=expense: office.act(team.finance, e, "reject", "Hors budget"),
        )
        assert all(a.status_code < 500 for a in answers)
        client, _ = team.as_(team.finance)
        listed = client.get("/api/expenses").json()["expenses"]
        status = next(e["status"] for e in listed if e["id"] == expense)
        won = [a.json()["status"] for a in answers if a.status_code == 200]
        assert won and won.count(status) == len(won), (status, [a.text for a in answers])


def test_a_signature_is_declined_or_cancelled_never_both(
    team: Team, application: Any, app_engine: Engine
) -> None:
    application.state.file_store = MemoryFileStore()
    _sender(application)
    employee = team.user_id(app_engine, team.employee)
    signer, signer_csrf = team.as_(team.employee)
    sender, sender_csrf = team.as_(team.finance)
    for _ in range(ROUNDS):
        path = f"/api/signatures/{_send(team, team.finance, [{'user_id': employee}]).json()['id']}"
        _one_wins(
            _against(
                lambda p=path: signer.post(
                    f"{p}/decline", json={"reason": "Montant erroné"}, headers=signer_csrf
                ),
                lambda p=path: sender.post(
                    f"{p}/cancel", json={"reason": "Doublon"}, headers=sender_csrf
                ),
            )
        )


@pytest.mark.usefixtures("passkeys")
def test_an_account_is_closed_once(team: Team, app_engine: Engine) -> None:
    employee = team.user_id(app_engine, team.employee)
    client, csrf = team.as_(team.president)
    path, why = f"/api/people/{employee}/departure", {"rationale": "Fin de contrat"}
    _one_wins(together(lambda: client.post(path, json=why, headers=csrf)))
    with app_engine.connect() as c:
        traces = c.execute(
            text(
                "SELECT count(*) FROM jini.audit_events "
                "WHERE action = 'account.closed' AND resource_id = :u"
            ),
            {"u": employee},
        ).scalar_one()
    assert traces == 1


def test_a_team_never_loses_both_owners(chat: Chat, team: Team) -> None:  # noqa: F811
    """Chacun retire l'autre, ou les deux partent, au même instant : il en reste un."""
    boss, finance = chat.id(team.president), chat.id(team.finance)
    for n in range(ROUNDS):
        created = chat.post(team.president, "/teams", {"name": f"Duo {n}", "people": [finance]})
        assert created.status_code == 201, created.text
        found = next(t for t in chat.get(team.president).json()["teams"] if t["name"] == f"Duo {n}")
        path = f"/teams/{found['id']}"
        named = chat.post(team.president, f"{path}/owners", {"person_id": finance, "owner": True})
        assert named.status_code == 200, named.text
        crossed = n % 2 == 0
        answers = _against(
            lambda p=path, who=finance if crossed else boss: chat.post(
                team.president, f"{p}/members/remove", {"person_id": who}
            ),
            lambda p=path, who=boss if crossed else finance: chat.post(
                team.finance, f"{p}/members/remove", {"person_id": who}
            ),
        )
        _one_wins(answers)


def test_a_closed_poll_takes_no_more_votes(chat: Chat, team: Team) -> None:  # noqa: F811
    group = chat.group(team.finance, team.president, team.employee)
    for _ in range(ROUNDS):
        poll = {"question": "Quel jour ?", "options": ["Lundi", "Mardi"]}
        sent = chat.post(team.finance, f"/conversations/{group}/polls", poll).json()
        option = sent["poll"]["options"][0]["id"]
        path = f"/messages/{sent['id']}"
        closed, *votes = _against(
            lambda p=path: chat.post(team.finance, f"{p}/close-poll"),
            *(
                lambda p=path, w=who, o=option: chat.post(w, f"{p}/vote", {"option_id": o})
                for who in (team.president, team.employee)
            ),
        )
        assert closed.status_code == 200, closed.text
        assert {v.status_code for v in votes} <= {200, 409}
        counted = next(m for m in chat.read(team.finance, group) if m["id"] == sent["id"])["poll"]
        assert len(counted["options"][0]["people"]) == [v.status_code for v in votes].count(200)
