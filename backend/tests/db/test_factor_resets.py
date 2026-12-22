"""Réinitialisation des facteurs (ADR-0014, ADR-0052, #70) : ouverte par l'administrateur
technique, identité confirmée par le Président ou deux fondateurs, exécutée dans l'ordre
(sessions fermées, facteurs retirés, mails), tracée, en ajout seul. Noms inventés."""

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.identity.roles import Capacity, Function
from jini.identity.zitadel_config import ZitadelConfigError
from jini.mail import MemorySender, RecoveryCode

from .capital_support import Team, _code


class FakeResetter:
    """Zitadel simulé : enregistre l'ordre des appels."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.fail = False

    def end_sessions(self, subject: str) -> int:
        self.calls.append(("end_sessions", subject))
        return 1

    def remove_factors(self, subject: str) -> int:
        if self.fail:
            raise ZitadelConfigError("GET /v2/users/x/authentication_methods", 200, "FACTORS_LEFT")
        self.calls.append(("remove_factors", subject))
        return 2

    def recovery_code(self, subject: str) -> RecoveryCode:
        self.calls.append(("recovery_code", subject))
        return RecoveryCode("K7Q2ZP")


@pytest.fixture
def resetter(application: Any) -> FakeResetter:
    fake = FakeResetter()
    application.state.factor_resetter = fake
    return fake


@pytest.fixture
def sender(application: Any) -> MemorySender:
    found = MemorySender(application.state.settings)
    application.state.mail_sender = found
    return found


def _profile(engine: Engine, team: Team, sub: str, given: str) -> str:
    user_id = team.user_id(engine, sub)
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "VALUES (:u, :g, 'Fictif', :e)"
            ),
            {"u": user_id, "g": given, "e": f"{given.lower()}@example.test"},
        )
    return user_id


@pytest.fixture
def numeric_subject(team: Team, migrator_engine: Engine) -> Iterator[Callable[[], str]]:
    """L'employé reçoit un identifiant à chiffres, comme ceux de Zitadel (le mail l'exige), une
    fois connecté ; l'ancien est remis à la fin pour le nettoyage."""
    digits = str(uuid.uuid4().int)[:18]
    statement = text("UPDATE jini.users SET idp_subject = :new WHERE idp_subject = :old")

    def swap() -> str:
        with migrator_engine.begin() as c:
            c.execute(statement, {"new": digits, "old": team.employee})
        return digits

    yield swap
    with migrator_engine.begin() as c:
        c.execute(statement, {"new": team.employee, "old": digits})


@pytest.fixture
def admin(team: Team, migrator_engine: Engine, create_user: Any, assign: Any) -> str:
    sub = create_user()
    assign(sub, function=Function.TECH_ADMIN)
    for who, name in (
        (sub, "Admin"),
        (team.president, "Pres"),
        (team.founder, "Fonda"),
        (team.employee, "Emma"),
        (team.finance, "Fina"),
    ):
        _profile(migrator_engine, team, who, name)
    return sub


def _open(team: Team, admin: str, person: str, engine: Engine) -> Any:
    client, csrf = team.as_(admin)
    body = {"person_id": team.user_id(engine, person), "reason": "Téléphone volé"}
    return client.post("/api/factor-resets", json=body, headers=csrf)


def test_resets_need_a_session(client: TestClient) -> None:
    assert client.get("/api/factor-resets").status_code == 401
    assert client.post("/api/factor-resets", json={}).status_code in (401, 403)
    assert client.post(f"/api/factor-resets/{uuid.uuid4()}/execute").status_code in (401, 403)


def test_an_employee_reset_is_confirmed_by_the_president_then_executed(
    team: Team,
    admin: str,
    app_engine: Engine,
    resetter: FakeResetter,
    sender: MemorySender,
    numeric_subject: Callable[[], str],
) -> None:
    # Une session ouverte de l'employé : elle sera fermée.
    employee, _ = team.as_(team.employee)
    assert employee.get("/api/auth/session").status_code == 200
    # Ni le Président, ni un fondateur, ni l'employé n'ouvrent une demande.
    for sub in (team.president, team.founder, team.employee):
        client, csrf = team.as_(sub)
        body = {"person_id": team.user_id(app_engine, team.finance), "reason": "Perdu"}
        assert client.post("/api/factor-resets", json=body, headers=csrf).status_code == 403
    opened = _open(team, admin, team.employee, app_engine)
    assert opened.status_code == 201, opened.text
    reset = opened.json()
    assert reset["status"] == "waiting" and reset["confirmed_by_role"] == "president"
    assert reset["needed"] == 1 and not reset["can_execute"]
    # Le Président est prévenu par un mail sans nom.
    assert [m.recipients for m in sender.sent] == [("pres@example.test",)]
    assert "Emma" not in sender.sent[0].text
    # Une seconde demande pour la même personne est refusée tant que la première court.
    assert _code(_open(team, admin, team.employee, app_engine)) == "factor_reset_open"

    # L'administrateur ne peut pas exécuter avant la confirmation.
    client, csrf = team.as_(admin)
    path = f"/api/factor-resets/{reset['id']}"
    assert _code(client.post(f"{path}/execute", headers=csrf)) == "factor_reset_refused"
    # Un fondateur n'est pas appelé à confirmer pour un employé : il ne voit pas la demande.
    founder, founder_csrf = team.as_(team.founder)
    assert founder.get("/api/factor-resets").json()["resets"] == []
    refused = founder.post(f"{path}/confirm", json={"method": "video"}, headers=founder_csrf)
    assert refused.status_code == 404
    # Le Président la voit et confirme en face à face.
    president, president_csrf = team.as_(team.president)
    kinds = {t["kind"] for t in president.get("/api/todo").json()["tasks"]}
    assert "factor_reset_confirm" in kinds
    [seen] = president.get("/api/factor-resets").json()["resets"]
    assert seen["can_confirm"] and seen["reason"] == "Téléphone volé"
    confirmed = president.post(
        f"{path}/confirm", json={"method": "in_person"}, headers=president_csrf
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "ready"
    kinds = {t["kind"] for t in president.get("/api/todo").json()["tasks"]}
    assert "factor_reset_confirm" not in kinds
    again = president.post(f"{path}/confirm", json={"method": "video"}, headers=president_csrf)
    assert _code(again) == "factor_reset_refused"

    sender.sent.clear()
    subject = numeric_subject()
    executed = client.post(f"{path}/execute", headers=csrf)
    assert executed.status_code == 200, executed.text
    assert executed.json()["status"] == "executed" and executed.json()["recovery_sent"]
    # Ordre : Zitadel après les sessions de Jini (fermées ci-dessous), puis le code.
    assert resetter.calls == [
        ("end_sessions", subject),
        ("remove_factors", subject),
        ("recovery_code", subject),
    ]
    assert employee.get("/api/auth/session").status_code == 401
    # Mails après : la personne reçoit son lien, tous les fondateurs sont prévenus.
    recipients = [m.recipients for m in sender.sent]
    assert recipients == [("emma@example.test",), ("fonda@example.test",)]
    assert "K7Q2ZP" in sender.sent[0].text and "password/set" in sender.sent[0].text
    assert "K7Q2ZP" not in sender.sent[1].text and "Emma" not in sender.sent[1].text
    assert _code(client.post(f"{path}/execute", headers=csrf)) == "factor_reset_refused"
    with app_engine.connect() as c:
        actions = c.execute(
            text("SELECT action FROM jini.audit_events WHERE resource_id = :r ORDER BY sequence"),
            {"r": reset["id"]},
        ).scalars()
        assert list(actions) == [
            "factor_reset.opened",
            "factor_reset.confirmed",
            "factor_reset.executed",
        ]


def test_a_sensitive_role_needs_two_founders(
    team: Team,
    admin: str,
    app_engine: Engine,
    migrator_engine: Engine,
    create_user: Any,
    assign: Any,
    resetter: FakeResetter,
    sender: MemorySender,
) -> None:
    # Sans second fondateur, la demande pour la finance est bloquée, jamais automatique.
    assert _code(_open(team, admin, team.finance, app_engine)) == "factor_reset_blocked"
    second = create_user()
    assign(second, capacity=Capacity.FOUNDER)
    _profile(migrator_engine, team, second, "Second")
    opened = _open(team, admin, team.finance, app_engine)
    assert opened.status_code == 201, opened.text
    reset = opened.json()
    assert reset["confirmed_by_role"] == "founders" and reset["needed"] == 2
    path = f"/api/factor-resets/{reset['id']}"
    # Le Président ne confirme pas pour un rôle sensible.
    president, president_csrf = team.as_(team.president)
    refused = president.post(f"{path}/confirm", json={"method": "video"}, headers=president_csrf)
    assert refused.status_code == 404
    for sub in (team.founder, second):
        client, csrf = team.as_(sub)
        done = client.post(f"{path}/confirm", json={"method": "video"}, headers=csrf)
        assert done.status_code == 200, done.text
    assert done.json()["status"] == "ready"
    # Zitadel laisse un facteur : rien n'est annoncé comme fait, la demande reste prête.
    resetter.fail = True
    client, csrf = team.as_(admin)
    assert _code(client.post(f"{path}/execute", headers=csrf)) == "accounts_unavailable"
    [still] = client.get("/api/factor-resets").json()["resets"]
    assert still["status"] == "ready"
    resetter.fail = False
    assert client.post(f"{path}/execute", headers=csrf).json()["status"] == "executed"


def test_reset_tables_are_append_only(
    team: Team, admin: str, app_engine: Engine, resetter: FakeResetter, sender: MemorySender
) -> None:
    reset = _open(team, admin, team.employee, app_engine).json()
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.factor_resets SET reason = 'x' WHERE id = :r",
            "DELETE FROM jini.factor_resets WHERE id = :r",
        ):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(statement), {"r": reset["id"]})
            c.rollback()
