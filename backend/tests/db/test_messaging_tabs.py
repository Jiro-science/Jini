"""Messagerie, étape D (#194) : onglets de Jini dans le canal d'un pôle (RG-40). Un onglet ne donne
aucun droit : la route du module décide, le filtre par pôle ne fait que réduire. Noms inventés."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.identity.roles import Function

from .test_budgets import _set
from .test_expenses import Office
from .test_expenses import office as office
from .test_messaging import Chat
from .test_messaging import chat as chat
from .test_messaging import shares as shares
from .test_messaging_comfort import TITLE, _general
from .test_vault import _add, _file
from .test_vault import store as store


def _channel(chat: Chat, sub: str) -> str:
    """Le canal du pôle de cette personne."""
    view = chat.get(sub).json()
    team = next(t["id"] for t in view["teams"] if t["kind"] == "department")
    return str(next(c["id"] for c in view["conversations"] if c["team_id"] == team))


def _tabs(chat: Chat, sub: str, conversation: str) -> list[str]:
    response = chat.get(sub, f"/conversations/{conversation}")
    assert response.status_code == 200, response.text
    found: list[str] = response.json()["tabs"]
    return found


def _get(office: Office, sub: str, path: str, department: str) -> Any:
    return office.team.as_(sub)[0].get(f"/api/{path}", params={"department": department})


def _move(engine: Engine, chat: Chat, sub: str, department: str) -> None:
    with engine.begin() as c:
        c.execute(
            text("UPDATE jini.function_assignments SET department_id = :d WHERE user_id = :u"),
            {"d": department, "u": chat.id(sub)},
        )


@pytest.mark.parametrize("path", ["expenses", "vault", "budgets"])
def test_the_routes_behind_the_tabs_need_a_session(client: TestClient, path: str) -> None:
    response = client.get(f"/api/{path}", params={"department": str(uuid.uuid4())})
    assert response.status_code == 401


def test_each_person_sees_only_their_tabs(
    chat: Chat, office: Office, migrator_engine: Engine, create_user: Any, assign: Any
) -> None:
    team = office.team
    admin = create_user()
    assign(admin, function=Function.TECH_ADMIN)
    channel = _channel(chat, office.head)
    assert _tabs(chat, office.head, channel) == ["budget", "expenses", "documents"]
    detail = chat.get(office.head, f"/conversations/{channel}").json()
    assert detail["department_id"] == office.ops
    # Un employé du pôle : ni budget, ni dépenses à valider.
    assert _tabs(chat, team.employee, channel) == ["documents"]
    # Un autre pôle, l'associé extérieur, l'administrateur technique : pas même le canal.
    for sub in (office.other, team.associate, admin):
        assert chat.get(sub, f"/conversations/{channel}").status_code == 404
    # Le canal de toute l'entreprise et un groupe n'ont pas d'onglet.
    assert _tabs(chat, office.head, _general(chat, office.head)) == []
    assert _tabs(chat, office.head, chat.group(office.head, team.employee)) == []
    # La finance rattachée au pôle : ses droits habituels.
    _move(migrator_engine, chat, team.finance, office.ops)
    assert _tabs(chat, team.finance, channel) == ["budget", "expenses", "documents"]
    # Le responsable change de pôle : le canal et ses onglets se ferment.
    _move(migrator_engine, chat, office.head, office.tech)
    assert chat.get(office.head, f"/conversations/{channel}").status_code == 404


def test_the_expenses_tab_only_narrows_what_one_sees(chat: Chat, office: Office) -> None:
    team = office.team
    mine = office.submit(team.employee).json()["id"]
    elsewhere = office.submit(office.other, department=office.tech).json()["id"]

    def ids(sub: str, department: str) -> set[str]:
        return {e["id"] for e in _get(office, sub, "expenses", department).json()["expenses"]}

    assert ids(office.head, office.ops) == {mine}
    assert ids(team.finance, office.ops) == {mine}
    assert ids(team.finance, office.tech) == {elsewhere}
    # Demander le pôle d'un autre n'ouvre rien : ni titre, ni montant.
    for sub, department in (
        (office.head, office.tech),
        (office.other, office.ops),
        (team.employee, office.tech),
    ):
        answer = _get(office, sub, "expenses", department)
        assert answer.json()["expenses"] == []
        assert TITLE not in answer.text and "25000" not in answer.text
    assert _get(office, team.associate, "expenses", office.ops).status_code == 403
    # Valider passe par la route actuelle et son circuit : pas sa propre dépense, pas un collègue.
    assert office.act(team.employee, mine, "approve").status_code == 403
    assert office.act(office.head, mine, "approve").status_code == 200


def test_the_budget_stays_with_the_head(office: Office) -> None:
    team = office.team
    assert _set(office, team.finance, "987654").status_code == 201
    head = team.as_(office.head)[0].get("/api/budgets").json()["lines"]
    assert [line["department_id"] for line in head] == [office.ops]
    for sub in (team.employee, team.associate):
        answer = team.as_(sub)[0].get("/api/budgets")
        assert answer.status_code == 403
        assert "987654" not in answer.text


def test_the_documents_tab_shows_what_is_shared_with_the_department(
    office: Office, store: Any, app_engine: Engine
) -> None:
    team = office.team

    def add(title: str, **audience: Any) -> None:
        added = _add(
            team,
            team.finance,
            title=title,
            category="other",
            sensitive=False,
            file_id=_file(team, team.finance, f"{uuid.uuid4().hex}.pdf"),
            **audience,
        )
        assert added.status_code == 201, added.text

    add("Planning des recharges", department_ids=[office.ops])
    add("Note de la finance", roles=["finance"])
    # Partagé avec le pôle et, à part, avec une personne d'un autre pôle.
    add(
        "Procédure de nuit",
        department_ids=[office.ops],
        person_ids=[team.user_id(app_engine, office.other)],
    )

    def titles(sub: str, department: str) -> set[str]:
        view = _get(office, sub, "vault", department).json()
        return {d["title"] for d in view["documents"]}

    both = {"Planning des recharges", "Procédure de nuit"}
    for sub in (team.employee, office.head, team.finance):
        assert titles(sub, office.ops) == both
    # Voir un document n'apprend pas avec quel pôle il est partagé.
    assert titles(office.other, office.ops) == set()
    assert "Procédure de nuit" in team.as_(office.other)[0].get("/api/vault").text
    assert titles(team.associate, office.ops) == set()
