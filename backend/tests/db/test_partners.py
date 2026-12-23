"""Partenaires (§6.I, #167) : création par la direction, visibilité par pôle, statut par le
référent, commentaires, passage à « signé » par la signature et contrat rangé au coffre-fort ;
ajout seul. Noms inventés."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.identity.roles import Function

from .capital_support import Team, _code
from .test_files import store as store
from .test_signatures import EXPIRES, _pdf, _sender


def _department(migrator_engine: Engine, *subs: str) -> str:
    """Un pôle, et les personnes données y exercent leur fonction."""
    with migrator_engine.begin() as c:
        department = c.execute(
            text("INSERT INTO jini.departments (code, name) VALUES (:c, :c) RETURNING id"),
            {"c": f"pole-{uuid.uuid4().hex[:8]}"},
        ).scalar_one()
        for sub in subs:
            c.execute(
                text(
                    "UPDATE jini.function_assignments SET department_id = :d "
                    "WHERE user_id = (SELECT id FROM jini.users WHERE idp_subject = :s)"
                ),
                {"d": department, "s": sub},
            )
    return str(department)


def _names(team: Team, sub: str) -> set[str]:
    client, _ = team.as_(sub)
    return {p["name"] for p in client.get("/api/partners").json()["partners"]}


def test_partners_need_a_session(client: TestClient) -> None:
    assert client.get("/api/partners").status_code == 401
    assert client.post("/api/partners", json={}).status_code in (401, 403)


def test_a_partner_is_followed_by_its_department_and_moved_by_its_referent(
    team: Team, app_engine: Engine, migrator_engine: Engine, create_user: Any, assign: Any
) -> None:
    other = create_user()
    assign(other, function=Function.EMPLOYEE)
    ops = _department(migrator_engine, team.employee)
    _department(migrator_engine, other)
    president, president_csrf = team.as_(team.president)
    body = {
        "name": "Station Akanda",
        "contact": "M. Fictif, 077 00 00 00",
        "reason": "Recharge des taxis la nuit",
        "department_ids": [ops],
        "referent_id": team.user_id(app_engine, team.president),
        "status": "in_discussion",
    }
    # Un employé ne crée pas ; un référent qui ne verrait pas la fiche est refusé.
    employee, employee_csrf = team.as_(team.employee)
    assert _code(employee.post("/api/partners", json=body, headers=employee_csrf)) == (
        "partner_refused"
    )
    blind = {**body, "referent_id": team.user_id(app_engine, other)}
    assert _code(president.post("/api/partners", json=blind, headers=president_csrf)) == (
        "partner_refused"
    )
    created = president.post("/api/partners", json=body, headers=president_csrf)
    assert created.status_code == 201, created.text
    partner = created.json()
    assert partner["status"] == "in_discussion" and partner["next_statuses"] == [
        "to_sign",
        "ended",
    ]

    # Visibilité : direction, fondateurs, le pôle concerné ; ni un autre pôle, ni l'associé.
    assert "Station Akanda" in _names(team, team.employee)
    assert "Station Akanda" in _names(team, team.founder)
    assert "Station Akanda" in _names(team, team.finance)
    assert "Station Akanda" not in _names(team, other)
    associate, _ = team.as_(team.associate)
    assert associate.get("/api/partners").status_code == 403
    outsider, outsider_csrf = team.as_(other)
    path = f"/api/partners/{partner['id']}"
    assert outsider.get(path).status_code == 404
    assert (
        outsider.post(f"{path}/comments", json={"body": "?"}, headers=outsider_csrf).status_code
        == 404
    )

    # Le pôle commente ; seul le référent change le statut ; « signé » jamais à la main.
    said = employee.post(
        f"{path}/comments", json={"body": "Ils ouvrent à 22 h"}, headers=employee_csrf
    )
    assert said.status_code == 201 and said.json()["comments"][0]["body"] == "Ils ouvrent à 22 h"
    move = {"status": "ended", "reason": "Trop loin"}
    assert _code(employee.post(f"{path}/status", json=move, headers=employee_csrf)) == (
        "partner_status_refused"
    )
    signed = {"status": "signed", "reason": "Signé sur papier"}
    assert _code(president.post(f"{path}/status", json=signed, headers=president_csrf)) == (
        "partner_status_refused"
    )
    ended = president.post(f"{path}/status", json=move, headers=president_csrf)
    assert ended.json()["status"] == "ended"
    reopened = president.post(
        f"{path}/status",
        json={"status": "in_discussion", "reason": "Ils rouvrent"},
        headers=president_csrf,
    )
    assert [h["status"] for h in reopened.json()["history"]] == [
        "in_discussion",
        "ended",
        "in_discussion",
    ]

    # Ajout seul, et « signé » exige une signature, même en base.
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.partners SET name = 'x'",
            "DELETE FROM jini.partner_comments",
            "UPDATE jini.partner_status_changes SET status = 'signed'",
        ):
            try:
                c.execute(text(statement))
            except Exception as error:
                assert "permission denied" in str(error)
                c.rollback()
            else:
                raise AssertionError(statement)
    with migrator_engine.connect() as c:
        try:
            c.execute(
                text(
                    "INSERT INTO jini.partner_status_changes "
                    "(partner_id, status, reason, changed_at) VALUES (:p, 'signed', 'main', now())"
                ),
                {"p": partner["id"]},
            )
        except Exception as error:
            assert "signed_by_signature" in str(error)
        else:
            raise AssertionError("signé sans signature")


def test_signing_moves_the_partner_to_signed_and_files_the_contract(
    team: Team, store: Any, application: Any, app_engine: Engine, migrator_engine: Engine
) -> None:
    _sender(application)
    ops = _department(migrator_engine, team.employee)
    president, president_csrf = team.as_(team.president)
    partner = president.post(
        "/api/partners",
        json={
            "name": "Garage Owendo",
            "reason": "Entretien de la flotte",
            "department_ids": [ops],
            "referent_id": team.user_id(app_engine, team.president),
            "status": "in_discussion",
        },
        headers=president_csrf,
    ).json()
    employee_id = team.user_id(app_engine, team.employee)
    request = {
        "title": "Contrat d'entretien",
        "file_id": _pdf(team, team.president),
        "expires_at": EXPIRES,
        "signers": [{"user_id": employee_id}],
        "partner_id": partner["id"],
    }
    # La finance n'est pas la référente : elle ne rattache pas la demande à la fiche.
    finance, finance_csrf = team.as_(team.finance)
    by_finance = {**request, "file_id": _pdf(team, team.finance)}
    assert _code(finance.post("/api/signatures", json=by_finance, headers=finance_csrf)) == (
        "partner_signature_refused"
    )
    ghost = {**request, "partner_id": str(uuid.uuid4())}
    assert _code(president.post("/api/signatures", json=ghost, headers=president_csrf)) == (
        "partner_not_found"
    )
    sent = president.post("/api/signatures", json=request, headers=president_csrf)
    assert sent.status_code == 201, sent.text
    path = f"/api/partners/{partner['id']}"
    assert president.get(path).json()["status"] == "to_sign"

    employee, employee_csrf = team.as_(team.employee)
    done = employee.post(
        f"/api/signatures/{sent.json()['id']}/sign",
        json={"consent": True, "document_sha256": sent.json()["document_sha256"], "values": {}},
        headers=employee_csrf,
    )
    assert done.status_code == 200 and done.json()["status"] == "completed", done.text
    after = president.get(path).json()
    assert after["status"] == "signed" and after["history"][0]["by"] is None
    # Contrat signé au coffre-fort : la direction le voit ; pas l'employé qui a signé.
    vault = {d["title"] for d in president.get("/api/vault").json()["documents"]}
    assert "Partenariat Garage Owendo (signé)" in vault
    assert "Partenariat Garage Owendo (signé)" not in {
        d["title"] for d in employee.get("/api/vault").json()["documents"]
    }
