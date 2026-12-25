"""Administrateur technique élargi (ADR-0062) : un test d'autorisation par nouveau droit, un test de
refus par interdit. Noms inventés."""

import uuid
from typing import Any

import pytest
from sqlalchemy import Engine, text

from jini.http.route_check import iter_api_routes
from jini.identity.roles import Function
from jini.mail import MemorySender, NotificationTitle

from .capital_support import Team, _code
from .test_expenses import Office
from .test_expenses import office as office
from .test_files import store as store
from .test_messaging import Chat
from .test_messaging import chat as chat
from .test_messaging_teams import _actions, _channel, _create, _teams_of

ADMIN = "/administration/teams"
MAY = {
    "employees.register",
    "accounts.support",
    "messaging.teams_administer",
    "settings.technical",
    "messaging.use",
}


@pytest.fixture
def admin(create_user: Any, assign: Any) -> str:
    sub = str(create_user())
    assign(sub, function=Function.TECH_ADMIN)
    return sub


@pytest.fixture
def mails(team: Team, app_engine: Engine) -> MemorySender:
    """Chacun a une adresse ; les mails restent en mémoire."""
    sender = MemorySender(team.application.state.settings)
    team.application.state.mail_sender = sender
    with app_engine.begin() as c:
        for role in ("president", "finance", "founder", "employee"):
            c.execute(
                text(
                    "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                    "VALUES (:u, :g, 'Fictif', :e) ON CONFLICT (user_id) DO UPDATE SET email = :e"
                ),
                {
                    "u": team.user_id(app_engine, getattr(team, role)),
                    "g": role.capitalize(),
                    "e": f"{role}@example.test",
                },
            )
    return sender


def _told(sender: MemorySender, title: NotificationTitle) -> set[str]:
    return {r for m in sender.sent if title.value in m.text for r in m.recipients}


def _post(team: Team, sub: str, path: str, body: Any = None) -> Any:
    client, csrf = team.as_(sub)
    return client.post(path, json=body, headers=csrf)


# --- Équipes communes ---


def test_he_keeps_a_team_he_is_not_in(
    chat: Chat, team: Team, admin: str, mails: MemorySender, app_engine: Engine
) -> None:
    made = {
        "name": "Dépôt",
        "owner_id": chat.id(team.finance),
        "people": [chat.id(team.employee)],
    }
    assert chat.post(admin, ADMIN, made).status_code == 201
    [line] = [t for t in chat.get(admin, ADMIN).json()["teams"] if t["name"] == "Dépôt"]
    path = f"{ADMIN}/{line['id']}"
    assert line["id"] in _teams_of(chat, team.finance) & _teams_of(chat, team.employee)
    assert line["id"] not in _teams_of(chat, admin)

    assert chat.post(admin, f"{path}/name", {"name": "Dépôt nord"}).status_code == 200
    someone = {"person_id": chat.id(team.president)}
    assert chat.post(admin, f"{path}/members", someone).status_code == 200
    # Les propriétaires apprennent qui entre par ce chemin.
    assert _told(mails, NotificationTitle.TEAM_ADMINISTERED) == {"finance@example.test"}
    named = {**someone, "owner": True}
    assert chat.post(admin, f"{path}/owners", named).status_code == 200
    gone = {"person_id": chat.id(team.finance)}
    assert chat.post(admin, f"{path}/members/remove", gone).status_code == 200
    # Le dernier propriétaire reste, comme pour tout le monde.
    assert chat.post(admin, f"{path}/members/remove", someone).status_code == 403
    assert chat.post(admin, f"{path}/closed", {"closed": True}).status_code == 200
    [line] = [t for t in chat.get(admin, ADMIN).json()["teams"] if t["id"] == line["id"]]
    assert (line["name"], line["closed"]) == ("Dépôt nord", True)
    assert {m["id"]: m["owner"] for m in line["members"]} == {
        chat.id(team.president): True,
        chat.id(team.employee): False,
    }
    assert _actions(app_engine, line["id"]) == [
        "message_team.created",
        "message_team.settings_changed",
        "message_team.member_added",
        "message_team.owner_added",
        "message_team.member_removed",
        "message_team.closed",
    ]


def test_he_never_opens_a_team_to_himself(chat: Chat, team: Team, admin: str) -> None:
    made = _create(chat, team.finance, team.employee)
    me = chat.id(admin)
    path = f"{ADMIN}/{made['id']}"
    for where, body in (
        (f"{path}/members", {"person_id": me}),
        (f"{path}/owners", {"person_id": me, "owner": True}),
        (ADMIN, {"name": "À moi", "owner_id": me}),
        (ADMIN, {"name": "À moi", "owner_id": chat.id(team.finance), "people": [me]}),
    ):
        assert chat.post(admin, where, body).status_code == 403, where
    # Les écrans des membres lui restent fermés aussi.
    assert chat.post(admin, f"/teams/{made['id']}/members", {"person_id": me}).status_code == 404
    assert made["id"] not in _teams_of(chat, admin)


def test_he_reads_nothing_of_a_team_he_keeps(chat: Chat, team: Team, admin: str) -> None:
    made = _create(chat, team.finance, team.employee)
    secret = _channel(chat, team.finance, made["id"], team.employee)
    chat.say(team.finance, made["general"], "Phrase-secrete-8842")
    for conversation in (made["general"], secret):
        assert chat.get(admin, f"/conversations/{conversation}/messages").status_code == 404
        assert conversation not in chat.seen_by(admin)
    seen = chat.get(admin, ADMIN).text
    for hidden in ("Phrase-secrete-8842", "Recrutement-7731", secret, made["general"]):
        assert hidden not in seen


def test_he_does_not_touch_the_teams_jini_or_the_direction_keep(
    chat: Chat, office: Office, admin: str
) -> None:
    team = office.team
    rule = {"name": "Tout le monde", "people": [], "rule": {"kind": "everyone"}}
    assert chat.post(team.president, "/teams", rule).status_code == 201
    known = chat.get(team.president).json()["teams"]
    kept = {t["id"] for t in known if t["kind"] in ("company", "department") or t["rule"]}
    assert len(kept) >= 2
    kept |= {t["id"] for t in chat.get(office.head).json()["teams"] if t["kind"] == "department"}
    assert not kept & {t["id"] for t in chat.get(admin, ADMIN).json()["teams"]}
    someone = {"person_id": chat.id(team.employee)}
    for team_id in [*kept, str(uuid.uuid4())]:
        path = f"{ADMIN}/{team_id}"
        for where, body in (
            (f"{path}/name", {"name": "Autre"}),
            (f"{path}/closed", {"closed": True}),
            (f"{path}/members", someone),
            (f"{path}/members/remove", someone),
            (f"{path}/owners", {**someone, "owner": True}),
        ):
            answer = chat.post(admin, where, body)
            assert (answer.status_code, _code(answer)) == (404, "team_not_found"), where


def test_only_he_uses_these_routes(chat: Chat, team: Team, admin: str) -> None:
    made = _create(chat, team.finance)
    for sub in (team.president, team.finance, team.founder, team.employee, team.associate):
        assert chat.get(sub, ADMIN).status_code == 403
        renamed = chat.post(sub, f"{ADMIN}/{made['id']}/name", {"name": "Autre"})
        assert renamed.status_code == 403
        assert team.as_(sub)[0].get("/api/people/accounts").status_code == 403
        assert team.as_(sub)[0].get("/api/settings/technical").status_code == 403


# --- Comptes ---


def _employee(team: Team, admin: str, department: str) -> str:
    person = {"given_name": "Noé", "family_name": "Inventé", "department_id": department}
    person["email"] = f"noe-{uuid.uuid4().hex[:8]}@example.org"
    done = _post(team, admin, "/api/people/employees", person)
    assert done.status_code == 201, done.text
    return str(done.json()["user_id"])


def _account(team: Team, admin: str, user_id: str) -> dict[str, Any]:
    body = team.as_(admin)[0].get("/api/people/accounts").json()
    found: dict[str, Any] = next(a for a in body["accounts"] if a["user_id"] == user_id)
    return found


def test_he_registers_an_employee_and_the_overseers_know(
    office: Office, admin: str, mails: MemorySender, passkeys: Any
) -> None:
    _employee(office.team, admin, office.ops)
    told = _told(mails, NotificationTitle.EMPLOYEE_REGISTERED)
    assert told == {"president@example.test", "founder@example.test"}


def test_he_moves_the_employee_he_registered(
    office: Office, admin: str, mails: MemorySender, passkeys: Any, app_engine: Engine
) -> None:
    team = office.team
    user_id = _employee(team, admin, office.ops)
    assert _account(team, admin, user_id)["movable_from"] == office.ops
    team.clock.advance(minutes=1)
    moved = _post(team, admin, f"/api/people/{user_id}/department", {"department_id": office.tech})
    assert moved.json() == {"sent": True}, moved.text
    assert _account(team, admin, user_id)["movable_from"] == office.tech
    assert _told(mails, NotificationTitle.EMPLOYEE_MOVED) == {
        "president@example.test",
        "founder@example.test",
    }
    with app_engine.connect() as c:
        rows = c.execute(
            text(
                "SELECT function, department_id::text, ended_at IS NULL AS open "
                "FROM jini.function_assignments WHERE user_id = :u ORDER BY started_at"
            ),
            {"u": user_id},
        ).all()
    assert [tuple(r) for r in rows] == [
        ("employee", office.ops, False),
        ("employee", office.tech, True),
    ]


def test_he_moves_nobody_who_holds_a_power_nor_himself(
    office: Office, admin: str, app_engine: Engine, mails: MemorySender
) -> None:
    team = office.team
    for sub in (admin, office.head, team.finance, team.president, team.founder, team.associate):
        user_id = team.user_id(app_engine, sub)
        answer = _post(
            team, admin, f"/api/people/{user_id}/department", {"department_id": office.tech}
        )
        assert (answer.status_code, _code(answer)) == (403, "employee_move_refused")


def test_an_invitation_is_sent_again_only_while_unused(
    office: Office, admin: str, mails: MemorySender, passkeys: Any, app_engine: Engine
) -> None:
    team = office.team
    user_id = _employee(team, admin, office.ops)
    waiting = _account(team, admin, user_id)
    assert waiting["invitation_pending"] and waiting["passkey_count"] is None
    before = len(mails.sent)
    assert _post(team, admin, f"/api/people/{user_id}/invitation").json() == {"sent": True}
    assert len(mails.sent) == before + 1
    # Déjà venu dans Jini : son accès perdu suit le déblocage confirmé (ADR-0052).
    team.as_(team.employee)
    used = team.user_id(app_engine, team.employee)
    answer = _post(team, admin, f"/api/people/{used}/invitation")
    assert (answer.status_code, _code(answer)) == (409, "invitation_used")


def test_the_state_of_an_account_says_nothing_else(
    office: Office, admin: str, mails: MemorySender, app_engine: Engine
) -> None:
    team = office.team
    team.as_(team.finance)
    body = team.as_(admin)[0].get("/api/people/accounts")
    for line in body.json()["accounts"]:
        assert set(line) == {
            "user_id",
            "name",
            "status",
            "last_login_at",
            "passkey_count",
            "invitation_pending",
            "movable_from",
        }
    seen = _account(team, admin, team.user_id(app_engine, team.finance))
    assert seen["last_login_at"] and seen["passkey_count"] and not seen["invitation_pending"]
    assert "example.test" not in body.text and "finance" not in body.text.replace("Finance", "")


# --- Réglages techniques ---


CHANGED = {
    "file_max_mb": "25",
    "signup_link_days": "10",
    "messaging_teams_created": "30",
    "messaging_channels_created": "150",
}


def test_he_changes_the_technical_settings_and_the_overseers_know(
    team: Team, admin: str, mails: MemorySender
) -> None:
    client, _ = team.as_(admin)
    why = {"rationale": "Photos plus lourdes"}
    for key, value in CHANGED.items():
        body = {"key": key, "value": value, **why}
        assert _post(team, admin, "/api/settings/technical", body).status_code == 200
    view = client.get("/api/settings/technical").json()
    assert {s["key"]: s["value"] for s in view["settings"]} == CHANGED
    assert _told(mails, NotificationTitle.TECHNICAL_SETTING_CHANGED) == {
        "president@example.test",
        "founder@example.test",
    }


def test_the_settings_of_the_president_stay_his(
    team: Team, admin: str, mails: MemorySender
) -> None:
    client, _ = team.as_(admin)
    changed = {
        "key": "expense_double_validation_xaf",
        "value": "900000",
        "rationale": "Décidé en réunion",
    }
    assert _post(team, team.president, "/api/settings", changed).status_code == 200
    refused = _post(team, admin, "/api/settings/technical", {**changed, "value": "1"})
    assert (refused.status_code, _code(refused)) == (403, "setting_not_technical")
    assert _post(team, admin, "/api/settings", changed).status_code == 403
    assert client.get("/api/settings").status_code == 403
    assert "expense_double_validation_xaf" not in client.get("/api/settings/technical").text


# --- Tout le reste ---


def test_every_other_route_is_closed_to_him(team: Team, application: Any, admin: str) -> None:
    from jini.identity.permissions import BASE_PERMISSIONS

    client, csrf = team.as_(admin)
    opened = MAY | {p.value for p in BASE_PERMISSIONS} | {"public"}
    closed = 0
    for route in iter_api_routes(application):
        if route.permission in opened:
            continue
        path = route.path
        while "{" in path:
            path = path[: path.index("{")] + str(uuid.uuid4()) + path[path.index("}") + 1 :]
        for method in route.methods:
            closed += 1
            answer = client.request(method, path, headers=csrf)
            assert answer.status_code == 403, f"{method} {route.path}"
    # Argent, capital, paie, décisions, réglages, déblocages : tout y est.
    assert closed > 100
