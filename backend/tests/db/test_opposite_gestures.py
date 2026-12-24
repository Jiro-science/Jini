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
