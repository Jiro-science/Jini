"""Débloquer un compte (ADR-0052, porteur 22/12/2026) : le Président ou un fondateur débloque
en une fois, jamais soi-même ; exécuté dans l'ordre (sessions fermées, facteurs retirés, mails),
tracé, en ajout seul. Noms inventés."""

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.identity.roles import Function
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

    def lock_password(self, subject: str) -> None:
        self.calls.append(("lock_password", subject))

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


def _unlock(team: Team, actor: str, person: str, engine: Engine) -> Any:
    client, csrf = team.as_(actor)
    body = {
        "person_id": team.user_id(engine, person),
        "reason": "Téléphone volé",
        "method": "video",
    }
    return client.post("/api/factor-resets", json=body, headers=csrf)


def test_resets_need_a_session(client: TestClient) -> None:
    assert client.get("/api/factor-resets").status_code == 401
    assert client.post("/api/factor-resets", json={}).status_code in (401, 403)


def test_the_president_unlocks_an_employee_in_one_go(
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
    # Ni l'administrateur technique, ni la finance, ni l'employé ne débloquent.
    for sub in (admin, team.finance, team.employee):
        assert _unlock(team, sub, team.president, app_engine).status_code == 403
    # Personne ne se débloque soi-même.
    assert _unlock(team, team.president, team.president, app_engine).status_code == 403
    # Le Président voit les personnes à débloquer, sans lui-même.
    president, _ = team.as_(team.president)
    listed = president.get("/api/factor-resets").json()
    names = {p["name"] for p in listed["people"]}
    assert "Emma Fictif" in names and "Pres Fictif" not in names

    employee_id = team.user_id(app_engine, team.employee)
    subject = numeric_subject()
    client, csrf = team.as_(team.president)
    body = {"person_id": employee_id, "reason": "Téléphone volé", "method": "video"}
    done = client.post("/api/factor-resets", json=body, headers=csrf)
    assert done.status_code == 201, done.text
    assert done.json()["recovery_sent"] and done.json()["method"] == "video"
    # Ordre : Zitadel après les sessions de Jini (fermées ci-dessous), puis le code.
    assert resetter.calls == [
        ("end_sessions", subject),
        ("remove_factors", subject),
        ("lock_password", subject),
        ("recovery_code", subject),
    ]
    assert employee.get("/api/auth/session").status_code == 401
    # La personne reçoit son lien, tous les fondateurs sont prévenus sans nom ni code.
    recipients = [m.recipients for m in sender.sent]
    assert recipients == [("emma@example.test",), ("fonda@example.test",)]
    assert "K7Q2ZP" in sender.sent[0].text and "password/set" in sender.sent[0].text
    assert "K7Q2ZP" not in sender.sent[1].text and "Emma" not in sender.sent[1].text
    [seen] = president.get("/api/factor-resets").json()["resets"]
    assert seen["person_name"] == "Emma Fictif" and seen["done_by_name"] == "Pres Fictif"
    # Un employé ne voit rien.
    other, _ = team.as_(team.finance)
    assert other.get("/api/factor-resets").status_code == 403
    with app_engine.connect() as c:
        actions = c.execute(
            text("SELECT action FROM jini.audit_events WHERE resource_id = :r ORDER BY sequence"),
            {"r": seen["id"]},
        ).scalars()
        assert list(actions) == ["factor_reset.executed"]


def test_a_founder_unlocks_the_president_and_failures_are_never_done(
    team: Team, admin: str, app_engine: Engine, resetter: FakeResetter, sender: MemorySender
) -> None:
    # Zitadel laisse un facteur : rien n'est annoncé comme fait.
    resetter.fail = True
    assert _code(_unlock(team, team.founder, team.president, app_engine)) == (
        "accounts_unavailable"
    )
    founder, _ = team.as_(team.founder)
    assert founder.get("/api/factor-resets").json()["resets"] == []
    resetter.fail = False
    done = _unlock(team, team.founder, team.president, app_engine)
    assert done.status_code == 201, done.text
    # Un second déblocage dans la foulée (double clic, deux fondateurs à la fois) s'arrête :
    # un seul code de récupération (audit F2).
    calls = len(resetter.calls)
    assert _code(_unlock(team, team.founder, team.president, app_engine)) == "factor_reset_recent"
    assert len(resetter.calls) == calls


def test_reset_tables_are_append_only(
    team: Team, admin: str, app_engine: Engine, resetter: FakeResetter, sender: MemorySender
) -> None:
    reset = _unlock(team, team.president, team.employee, app_engine).json()
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.factor_resets SET reason = 'x' WHERE id = :r",
            "DELETE FROM jini.factor_resets WHERE id = :r",
        ):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(statement), {"r": reset["id"]})
            c.rollback()
