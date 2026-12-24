"""Inscription (#19, SPEC §3.4) : lien à durée limitée, compte en attente sans droit, activé par
une décision ; doublons et liens servis refusés ; inscription d'un employé par l'administrateur
technique. Noms inventés."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.identity.roles import Function
from jini.mail import MemorySender, NotificationTitle

from .capital_support import Team, _code
from .test_expenses import Office
from .test_expenses import office as office
from .test_lot_cloture_pouvoirs import _decision, _post

PERSON = {"given_name": "Noé", "family_name": "Inventé", "email": "noe.invente@example.org"}


def _link(team: Team, purpose: str = "shareholder") -> str:
    created = _post(team, team.finance, "/api/people/signup-links", {"purpose": purpose})
    assert created.status_code == 201, created.text
    return str(created.json()["url"]).rsplit("/", 1)[1]


def _status(engine: Engine, user_id: str) -> str:
    with engine.connect() as c:
        return str(
            c.execute(
                text("SELECT status FROM jini.users WHERE id = :u"), {"u": user_id}
            ).scalar_one()
        )


def test_a_signup_link_creates_a_pending_account_activated_by_a_decision(
    team: Team, application: Any, app_engine: Engine, passkeys: Any
) -> None:
    assert (
        _post(
            team, team.employee, "/api/people/signup-links", {"purpose": "shareholder"}
        ).status_code
        == 403
    )
    token = _link(team)
    public = TestClient(application, base_url="https://jini.test")
    assert public.get(f"/api/signup/{token}").json()["purpose"] == "shareholder"
    bad = public.post(f"/api/signup/{token}", json={**PERSON, "email": "pas-une-adresse"})
    assert _code(bad) == "person_invalid"
    done = public.post(f"/api/signup/{token}", json=PERSON)
    assert done.status_code == 201 and done.json()["status"] == "pending", done.text
    # Un lien ne sert qu'une fois ; une adresse connue est refusée.
    assert _code(public.post(f"/api/signup/{token}", json=PERSON)) == "signup_link_invalid"
    again = public.post(f"/api/signup/{_link(team)}", json=PERSON)
    assert _code(again) == "person_exists"
    # Le compte attend une décision : listé pour le Président, sans droit.
    president, _ = team.as_(team.president)
    pending = president.get("/api/people/pending").json()["people"]
    person = next(p for p in pending if p["name"] == "Noé Inventé")
    assert person["purpose"] == "shareholder"
    assert _status(app_engine, person["user_id"]) == "pending"
    grant = {
        "kind": "grant_capacity",
        "person_id": person["user_id"],
        "capacity": "external_shareholder",
    }
    recorded = _decision(team, team.president, appointments=[grant])
    assert recorded.status_code == 201, recorded.text
    assert _status(app_engine, person["user_id"]) == "active"


def test_an_expired_or_unknown_link_is_refused(
    team: Team, application: Any, migrator_engine: Engine, passkeys: Any
) -> None:
    token = _link(team)
    with migrator_engine.begin() as c:
        c.execute(text("UPDATE jini.signup_links SET expires_at = now() - interval '1 minute'"))
    public = TestClient(application, base_url="https://jini.test")
    assert _code(public.get(f"/api/signup/{token}")) == "signup_link_invalid"
    assert _code(public.get("/api/signup/inconnu")) == "signup_link_invalid"


def test_the_tech_admin_registers_an_employee(
    office: Office, create_user: Any, assign: Any, app_engine: Engine, passkeys: Any
) -> None:
    team = office.team
    body = {**PERSON, "email": "employe.invente@example.org", "department_id": office.ops}
    assert _post(team, team.president, "/api/people/employees", body).status_code == 403
    admin = create_user()
    assign(admin, function=Function.TECH_ADMIN)
    sender = MemorySender(team.application.state.settings)
    team.application.state.mail_sender = sender
    with app_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "VALUES (:u, 'Pres', 'Fictif', 'pres@example.test')"
            ),
            {"u": team.user_id(app_engine, team.president)},
        )
    done = _post(team, admin, "/api/people/employees", body)
    assert done.status_code == 201, done.text
    # Le Président est prévenu, sans le nom (audit F3) ; les fondateurs aussi : test_tech_admin.py.
    alert = NotificationTitle.EMPLOYEE_REGISTERED.value
    notices = [m for m in sender.sent if alert in m.text]
    assert [m.recipients for m in notices] == [("pres@example.test",)]
    assert "invente" not in notices[0].text
    user = done.json()["user_id"]
    assert _status(app_engine, user) == "active"
    with app_engine.connect() as c:
        function = c.execute(
            text("SELECT function FROM jini.function_assignments WHERE user_id = :u"), {"u": user}
        ).scalar_one()
    assert function == "employee"  # sans pouvoir


def test_signup_tables_are_append_only(team: Team, app_engine: Engine, passkeys: Any) -> None:
    _link(team)
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.signup_links SET purpose = 'employee'",
            "DELETE FROM jini.signup_uses",
        ):
            try:
                c.execute(text(statement))
            except Exception as error:
                assert "permission denied" in str(error)
                c.rollback()
            else:
                raise AssertionError(statement)
