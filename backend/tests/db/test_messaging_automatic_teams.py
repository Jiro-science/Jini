"""Équipes automatiques (ADR-0056, #231, RG-44) : entrée et sortie par la règle, qui la choisit,
changement de mode, exclusion par la direction. Noms inventés."""

import uuid
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from jini.identity.roles import Function
from jini.messaging import ownership

from .capital_support import Team, _code
from .test_files import store as store
from .test_messaging import Chat
from .test_messaging import chat as chat
from .test_messaging import shares as shares
from .test_messaging_teams import (
    HIDDEN_NAME,
    _actions,
    _channel,
    _create,
    _end_functions,
    _member,
    _owner,
    _team,
    _teams_of,
)
from .test_partners import _department

WHY = "Conflit grave, décision du 23 décembre"


def _automatic(chat: Chat, sub: str, kind: str, *people: str, **rule: Any) -> dict[str, Any]:
    body = {
        "name": "Automatique",
        "people": [chat.id(p) for p in people],
        "rule": {"kind": kind, **rule},
    }
    response = chat.post(sub, "/teams", body)
    assert response.status_code == 201, response.text
    general = response.json()["id"]
    return {**_team(chat, sub, chat.line(sub, general)["team_id"]), "general": general}


def _set(chat: Chat, sub: str, team_id: str, kind: str | None, **rule: Any) -> Any:
    body = {"rule": {"kind": kind, **rule} if kind else None}
    return chat.post(sub, f"/teams/{team_id}/rule", body)


def _exclude(chat: Chat, sub: str, team_id: str, person: str, reason: str = WHY) -> Any:
    return chat.post(
        sub, f"/teams/{team_id}/exclusions", {**_member(chat, person), "reason": reason}
    )


def _present(engine: Engine, team_id: str) -> dict[str, bool]:
    with engine.connect() as c:
        rows = c.execute(
            text(
                "SELECT user_id, by_rule FROM jini.message_team_members "
                "WHERE team_id = :t AND removed_at IS NULL"
            ),
            {"t": team_id},
        )
        return {str(uid): by_rule for uid, by_rule in rows}


@pytest.mark.parametrize(
    ("kind", "inside", "outside"),
    [
        ("everyone", ["president", "finance", "founder", "employee", "associate"], []),
        ("employees", ["president", "finance", "founder", "employee"], ["associate"]),
        ("shareholders", ["founder", "associate"], ["finance", "employee"]),
    ],
)
def test_the_rule_brings_people_in(
    chat: Chat, team: Team, kind: str, inside: list[str], outside: list[str]
) -> None:
    mine = _automatic(chat, team.president, kind)
    for name in inside:
        assert mine["id"] in _teams_of(chat, getattr(team, name)), name
    for name in outside:
        sub = getattr(team, name)
        assert mine["id"] not in _teams_of(chat, sub), name
        assert chat.get(sub, f"/conversations/{mine['general']}").status_code == 404
    assert mine["rule"]["kind"] == kind
    recorded = _present(chat.engine, mine["id"])
    assert set(recorded) == {chat.id(getattr(team, n)) for n in inside} | {chat.id(team.president)}
    # Le créateur est là à la main : il ne dépend pas de la règle.
    assert not recorded[chat.id(team.president)]


def test_a_newcomer_enters_at_once_and_reads_the_open_channels(
    chat: Chat, team: Team, create_user: Any, assign: Any
) -> None:
    mine = _automatic(chat, team.president, "employees")
    private = _channel(chat, team.president, mine["id"], team.finance)
    chat.say(team.president, mine["general"], "Avant son arrivée")
    newcomer = create_user()
    assign(newcomer, function=Function.EMPLOYEE)
    # Avant même le passage du worker : l'accès suit la règle, la trace vient ensuite.
    assert [m["body"] for m in chat.read(newcomer, mine["general"])] == ["Avant son arrivée"]
    assert chat.id(newcomer) not in _present(chat.engine, mine["id"])
    ownership.settle_all(chat.engine, team.clock())
    assert _present(chat.engine, mine["id"])[chat.id(newcomer)]
    before = _actions(chat.engine, mine["id"])
    assert "message_team.member_entered" in before
    ownership.settle_all(chat.engine, team.clock())
    assert _actions(chat.engine, mine["id"]) == before
    # Jamais dans un canal privé.
    assert private not in chat.seen_by(newcomer)
    assert chat.get(newcomer, f"/conversations/{private}").status_code == 404


def test_losing_the_function_leaves_the_team_and_its_private_channels(
    chat: Chat, team: Team, migrator_engine: Engine, create_user: Any, assign: Any
) -> None:
    from jini.identity.roles import Capacity

    both = create_user()
    assign(both, function=Function.EMPLOYEE)
    assign(both, capacity=Capacity.EXTERNAL_SHAREHOLDER)
    mine = _automatic(chat, team.president, "employees")
    private = _channel(chat, team.president, mine["id"], both)
    chat.say(team.president, private, "Pendant")
    # La fonction se termine à l'heure réelle, un peu après celle du test.
    _end_functions(migrator_engine, both)
    team.clock.advance(minutes=5)
    assert mine["id"] not in _teams_of(chat, both)
    assert chat.get(both, f"/conversations/{private}").status_code == 404
    ownership.settle_all(chat.engine, team.clock())
    assert chat.id(both) not in _present(chat.engine, mine["id"])
    assert _actions(chat.engine, mine["id"])[-1] == "message_team.member_left"
    chat.say(team.president, private, "Après")
    former = next(f for f in chat.get(both).json()["former"] if f["name"] == HIDDEN_NAME)
    page = chat.get(both, f"/former/{former['id']}").json()["messages"]
    assert [m["body"] for m in page] == ["Pendant"]


def test_a_blocked_account_keeps_its_place(chat: Chat, team: Team, migrator_engine: Engine) -> None:
    mine = _automatic(chat, team.president, "employees")

    def status(value: str) -> None:
        with migrator_engine.begin() as c:
            c.execute(
                text("UPDATE jini.users SET status = :s WHERE idp_subject = :u"),
                {"s": value, "u": team.employee},
            )

    status("disabled")
    ownership.settle_all(chat.engine, team.clock())
    assert _present(chat.engine, mine["id"])[chat.id(team.employee)]
    assert chat.id(team.employee) not in _team(chat, team.president, mine["id"])["members"]


def test_a_head_only_rules_the_own_department(
    chat: Chat, team: Team, migrator_engine: Engine, assign: Any
) -> None:
    head = team.founder
    assign(head, function=Function.DEPARTMENT_HEAD)
    own = str(_department(migrator_engine, team.employee, head))
    other = str(_department(migrator_engine))
    view = chat.get(head).json()
    assert view["team_rules"] == ["departments"]
    assert [d["id"] for d in view["rule_departments"]] == [own]
    # Qui la règle placerait déjà : pour son seul pôle, et rien pour qui ne choisit pas de règle.
    assert set(view["rule_covers"]) == {own}
    assert set(view["rule_covers"][own]) == {chat.id(team.employee), chat.id(head)}
    simple = chat.get(team.employee).json()
    assert simple["team_rules"] == [] and simple["rule_covers"] == {}

    def create(sub: str, kind: str, *departments: str) -> Any:
        rule = {"kind": kind, "departments": list(departments)}
        return chat.post(sub, "/teams", {"name": "Essai", "rule": rule})

    for kind in ("everyone", "employees", "shareholders"):
        for sub in (head, team.employee):
            assert _code(create(sub, kind)) == "messaging_refused"
    for departments in ([other], [own, other], []):
        assert _code(create(head, "departments", *departments)) == "messaging_refused"
    assert _code(create(team.president, "departments", str(uuid.uuid4()))) == "department_not_found"
    assert create(team.employee, "unknown").status_code == 422

    mine = _automatic(chat, head, "departments", departments=[own])
    assert set(mine["members"]) == {chat.id(head), chat.id(team.employee)}
    assert mine["rule"]["departments"][0]["id"] == own
    assert mine["can_change_rule"] and not mine["can_exclude"]
    # Élargir ensuite est refusé de la même façon, et rien n'a bougé.
    for kind, departments in (("everyone", []), ("departments", [own, other])):
        refusal = _set(chat, head, mine["id"], kind, departments=departments)
        assert _code(refusal) == "messaging_refused"
    assert _team(chat, head, mine["id"])["rule"] == mine["rule"]


def test_only_an_owner_with_the_right_changes_the_mode(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.employee, team.president)
    assert not _team(chat, team.president, mine["id"])["can_change_rule"]
    assert _code(_set(chat, team.president, mine["id"], "everyone")) == "messaging_refused"
    assert _code(_set(chat, team.employee, mine["id"], "everyone")) == "messaging_refused"
    # Hors de l'équipe : elle n'existe pas.
    assert _code(_set(chat, team.finance, mine["id"], "everyone")) == "team_not_found"
    company = next(t for t in chat.get(team.president).json()["teams"] if t["kind"] == "company")
    assert _code(_set(chat, team.president, company["id"], "everyone")) == "messaging_refused"


def test_both_modes_keep_who_is_there(chat: Chat, team: Team) -> None:
    mine = _create(chat, team.president, team.employee)
    path = mine["id"]
    # Vers automatique : ceux de la règle entrent, l'employée ajoutée à la main reste.
    assert _set(chat, team.president, path, "shareholders").status_code == 200
    ids = {n: chat.id(getattr(team, n)) for n in ("president", "employee", "founder", "associate")}
    assert set(_team(chat, team.president, path)["members"]) == set(ids.values())
    assert _present(chat.engine, path) == {
        ids["president"]: False,
        ids["employee"]: False,
        ids["founder"]: True,
        ids["associate"]: True,
    }
    # Vers manuel : tout le monde reste, et peut de nouveau partir.
    remove = f"/teams/{path}/members/remove"
    refusal = chat.post(team.associate, remove, _member(chat, team.associate))
    assert _code(refusal) == "messaging_refused"
    assert _set(chat, team.president, path, None).status_code == 200
    assert set(_present(chat.engine, path)) == set(ids.values())
    assert not any(_present(chat.engine, path).values())
    assert chat.post(team.associate, remove, _member(chat, team.associate)).status_code == 200
    assert path not in _teams_of(chat, team.associate)
    actions = _actions(chat.engine, path)
    assert actions.count("message_team.member_entered") == 2
    assert "message_team.rule_set" in actions and "message_team.rule_removed" in actions


def test_who_the_rule_places_cannot_leave_others_can(chat: Chat, team: Team) -> None:
    mine = _automatic(chat, team.president, "shareholders", team.employee)
    remove = f"/teams/{mine['id']}/members/remove"
    for sub, person in ((team.founder, team.founder), (team.president, team.founder)):
        assert _code(chat.post(sub, remove, _member(chat, person))) == "messaging_refused"
    assert not _team(chat, team.founder, mine["id"])["can_leave"]
    assert _team(chat, team.employee, mine["id"])["can_leave"]
    assert chat.id(team.employee) not in mine["by_rule"]
    assert chat.post(team.employee, remove, _member(chat, team.employee)).status_code == 200


def test_nobody_excludes_the_president(chat: Chat, team: Team) -> None:
    mine = _automatic(chat, team.president, "everyone")
    assert _code(_exclude(chat, team.finance, mine["id"], team.president)) == "messaging_refused"
    assert mine["id"] in _teams_of(chat, team.president)
    offered = _team(chat, team.finance, mine["id"])["excludable"]
    assert chat.id(team.employee) in offered
    assert chat.id(team.president) not in offered and chat.id(team.finance) not in offered
    # Qui n'exclut personne n'apprend rien de cette liste.
    assert _team(chat, team.employee, mine["id"])["excludable"] == []


def test_the_direction_excludes_with_a_reason_until_it_readmits(chat: Chat, team: Team) -> None:
    mine = _automatic(chat, team.president, "employees", team.associate)
    target, path = team.employee, f"/teams/{mine['id']}"
    chat.post(team.president, f"{path}/owners", _owner(chat, team.founder))
    private = _channel(chat, team.president, mine["id"], target)
    # Un propriétaire hors direction, la personne elle-même, un associé : refusés.
    for sub in (team.founder, target, team.associate):
        assert _code(_exclude(chat, sub, mine["id"], target)) == "messaging_refused"
        assert _code(chat.get(sub, f"{path}/exclusions")) == "messaging_refused"
    for reason in ("", "  ", "x" * 501):
        assert _exclude(chat, team.president, mine["id"], target, reason).status_code == 422
    assert _code(_exclude(chat, team.president, mine["id"], team.president)) == "messaging_refused"
    assert _code(_exclude(chat, team.president, mine["id"], team.associate)) == "messaging_refused"
    assert mine["id"] in _teams_of(chat, target)

    # Un membre de la direction suffit, propriétaire ou non.
    assert _exclude(chat, team.finance, mine["id"], target).status_code == 200
    assert mine["id"] not in _teams_of(chat, target)
    for conversation in (mine["general"], private):
        assert chat.get(target, f"/conversations/{conversation}").status_code == 404
    with chat.engine.connect() as c:
        event = c.execute(
            text(
                "SELECT rationale, after FROM jini.audit_events WHERE resource_id = :t "
                "AND action = 'message_team.member_excluded'"
            ),
            {"t": mine["id"]},
        ).one()
    assert event.rationale == WHY and event.after == {"user_id": chat.id(target)}
    listed = chat.get(team.president, f"{path}/exclusions").json()["exclusions"]
    assert [(e["person_id"], e["excluded_by"]) for e in listed] == [
        (chat.id(target), chat.id(team.finance))
    ]
    assert WHY not in str(listed)

    # Ni le worker, ni un ajout à la main, ni un changement de mode ne la font revenir.
    ownership.settle_all(chat.engine, team.clock())
    added = chat.post(team.founder, f"{path}/members", _member(chat, target))
    assert _code(added) == "messaging_refused"
    assert _set(chat, team.president, mine["id"], None).status_code == 200
    assert _code(chat.post(team.founder, f"{path}/members", _member(chat, target))) == (
        "messaging_refused"
    )
    assert _set(chat, team.president, mine["id"], "everyone").status_code == 200
    assert mine["id"] not in _teams_of(chat, target)

    lift = f"{path}/exclusions/lift"
    assert _code(chat.post(team.founder, lift, _member(chat, target))) == "messaging_refused"
    assert _code(chat.post(target, lift, _member(chat, target))) == "team_not_found"
    assert chat.post(team.president, lift, _member(chat, target)).status_code == 200
    assert mine["id"] in _teams_of(chat, target)
    # Elle retrouve l'équipe, pas le canal privé : on l'y invite de nouveau.
    assert private not in chat.seen_by(target)
    assert "message_team.member_readmitted" in _actions(chat.engine, mine["id"])


def test_exclusion_covers_the_teams_made_by_jini(chat: Chat, team: Team) -> None:
    company = next(t for t in chat.get(team.president).json()["teams"] if t["kind"] == "company")
    assert company["can_exclude"] and not company["can_manage"]
    assert _exclude(chat, team.president, company["id"], team.employee).status_code == 200
    assert company["id"] not in _teams_of(chat, team.employee)
    assert chat.id(team.employee) not in _team(chat, team.president, company["id"])["members"]


def test_the_last_owner_is_not_excluded(chat: Chat, team: Team) -> None:
    mine = _automatic(chat, team.president, "employees")
    assert _code(_exclude(chat, team.finance, mine["id"], team.president)) == "messaging_refused"


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM jini.message_team_exclusions",
        "UPDATE jini.message_team_exclusions SET user_id = gen_random_uuid()",
        "UPDATE jini.message_team_exclusions SET excluded_by = gen_random_uuid()",
    ],
)
def test_the_application_cannot_rewrite_an_exclusion(chat: Chat, statement: str) -> None:
    with pytest.raises(DBAPIError, match="permission denied"), chat.engine.begin() as c:
        c.execute(text(statement))
