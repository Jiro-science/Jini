"""Messagerie : qui écrit à qui, crée, ajoute, lit, épingle et traite un signalement (SPEC §6.L,
RG-39 à RG-42). Tableaux de cas."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from jini.policies import messaging as policy
from jini.policies.messaging import (
    Conversation,
    Person,
    Team,
    in_team,
    may_change_participants,
    may_close_poll,
    may_contact,
    may_create_channel,
    may_create_group,
    may_create_team,
    may_forward,
    may_join_group,
    may_open_thread,
    may_pin,
    may_read,
    may_write,
    report_handlers,
    too_late,
)

TECH, FINANCE_DEPT = uuid.uuid4(), uuid.uuid4()


def who(*roles: str, dept: uuid.UUID | None = None, heads: bool = False) -> Person:
    departments = frozenset({dept} if dept else ())
    return Person(
        roles=frozenset(roles), departments=departments, heads=departments if heads else frozenset()
    )


NOBODY = who()
OUTSIDER = who("external_shareholder")
EMPLOYEE = who("employee", dept=TECH)
BOTH = who("employee", "external_shareholder", dept=TECH)
HEAD = who("department_head", dept=TECH, heads=True)
PRESIDENT = who("president")
FOUNDER = who("founder")
ADMIN = who("tech_admin")


@pytest.mark.parametrize(
    ("one", "other", "allowed"),
    [
        (EMPLOYEE, who("employee", dept=FINANCE_DEPT), True),
        (EMPLOYEE, PRESIDENT, True),
        (ADMIN, EMPLOYEE, True),
        # Seulement associé extérieur : la direction et les fondateurs, dans les deux sens.
        (OUTSIDER, PRESIDENT, True),
        (OUTSIDER, who("finance"), True),
        (OUTSIDER, who("general_manager"), True),
        (OUTSIDER, HEAD, True),
        (OUTSIDER, FOUNDER, True),
        (OUTSIDER, EMPLOYEE, False),
        (OUTSIDER, who("hr"), False),
        (OUTSIDER, ADMIN, False),
        (OUTSIDER, who("external_shareholder"), False),
        # Associé et employé : les deux comptent (RG-42).
        (BOTH, who("employee"), True),
        (BOTH, PRESIDENT, True),
        (BOTH, OUTSIDER, False),
        # Sans rôle en cours : pas de messagerie.
        (NOBODY, PRESIDENT, False),
        (EMPLOYEE, EMPLOYEE, False),
    ],
)
def test_who_may_write_to_whom(one: Person, other: Person, allowed: bool) -> None:
    assert may_contact(one, other) is allowed
    assert may_contact(other, one) is allowed


@pytest.mark.parametrize(
    ("person", "group", "team"),
    [
        (EMPLOYEE, True, False),
        (BOTH, True, False),
        (OUTSIDER, False, False),
        (NOBODY, False, False),
        (FOUNDER, True, False),
        (HEAD, True, True),
        (PRESIDENT, True, True),
        (who("finance"), True, True),
        (who("general_manager"), True, True),
    ],
)
def test_who_creates_groups_and_shared_teams(person: Person, group: bool, team: bool) -> None:
    assert may_create_group(person).allowed is group
    assert may_create_team(person).allowed is team


def test_anyone_with_a_role_joins_a_group() -> None:
    assert may_join_group(OUTSIDER).allowed
    assert not may_join_group(NOBODY).allowed


@pytest.mark.parametrize("person", [PRESIDENT, FOUNDER, ADMIN, HEAD, who("finance")])
@pytest.mark.parametrize("kind", ["direct", "group"])
def test_no_role_opens_a_conversation_one_is_not_part_of(person: Person, kind: str) -> None:
    conversation = Conversation(kind, participants=frozenset({EMPLOYEE.id, BOTH.id}))
    assert may_read(EMPLOYEE, conversation)
    assert not may_read(person, conversation)
    assert not may_write(person, conversation, EMPLOYEE).allowed
    assert not may_pin(person, conversation).allowed


COMPANY = Team("company")
DEPARTMENT = Team("department", department=TECH)
SHARED = Team("shared", members=frozenset({EMPLOYEE.id, PRESIDENT.id, OUTSIDER.id, HEAD.id}))


@pytest.mark.parametrize(
    ("person", "company", "department", "shared"),
    [
        (EMPLOYEE, True, True, True),
        (BOTH, True, True, False),
        (HEAD, True, True, True),
        # Aucun rôle n'ouvre le canal d'un pôle dont on n'est pas membre.
        (PRESIDENT, True, False, True),
        (FOUNDER, True, False, False),
        # Un associé extérieur n'entre dans aucune équipe, même inscrit par erreur.
        (OUTSIDER, False, False, False),
        (NOBODY, False, False, False),
    ],
)
def test_team_membership(person: Person, company: bool, department: bool, shared: bool) -> None:
    assert in_team(person, COMPANY) is company
    assert in_team(person, DEPARTMENT) is department
    assert in_team(person, SHARED) is shared


def test_losing_the_function_closes_teams_but_not_the_shareholder_side() -> None:
    after = Person(id=BOTH.id, roles=frozenset({"external_shareholder"}))
    assert not in_team(after, COMPANY) and not in_team(after, DEPARTMENT)
    assert not may_create_group(after).allowed
    assert may_contact(after, PRESIDENT) and not may_contact(after, EMPLOYEE)
    # La conversation déjà ouverte avec un collègue se lit encore, sans pouvoir y écrire.
    direct = Conversation("direct", participants=frozenset({after.id, EMPLOYEE.id}))
    assert may_read(after, direct)
    assert not may_write(after, direct, EMPLOYEE).allowed
    assert not may_write(EMPLOYEE, direct, after).allowed


def test_an_outsider_talks_in_a_group_but_does_not_change_it() -> None:
    group = Conversation("group", participants=frozenset({OUTSIDER.id, EMPLOYEE.id}))
    assert may_write(OUTSIDER, group).allowed
    assert not may_change_participants(OUTSIDER, group).allowed
    assert may_change_participants(EMPLOYEE, group).allowed
    assert not may_change_participants(PRESIDENT, group).allowed


@pytest.mark.parametrize("kind", ["direct", "channel"])
def test_only_a_group_changes_participants(kind: str) -> None:
    conversation = Conversation(
        kind,
        participants=frozenset({EMPLOYEE.id}),
        team=COMPANY if kind == "channel" else None,
    )
    assert not may_change_participants(EMPLOYEE, conversation).allowed


@pytest.mark.parametrize(
    ("person", "team", "allowed"),
    [
        (HEAD, DEPARTMENT, True),
        (EMPLOYEE, DEPARTMENT, False),
        (PRESIDENT, DEPARTMENT, False),
        (who("department_head", dept=FINANCE_DEPT, heads=True), DEPARTMENT, False),
        (PRESIDENT, SHARED, True),
        (HEAD, SHARED, True),
        (EMPLOYEE, SHARED, False),
        (PRESIDENT, COMPANY, False),
        (HEAD, Team("department", department=TECH, active=False), False),
    ],
)
def test_who_adds_a_channel(person: Person, team: Team, allowed: bool) -> None:
    assert may_create_channel(person, team).allowed is allowed


FINANCE_OF_TECH = who("finance", dept=TECH)
OTHER_HEAD_IN_TECH = Person(
    roles=frozenset({"department_head", "employee"}),
    departments=frozenset({TECH, FINANCE_DEPT}),
    heads=frozenset({FINANCE_DEPT}),
)


@pytest.mark.parametrize(
    ("person", "team", "allowed"),
    [
        (HEAD, DEPARTMENT, True),
        (FINANCE_OF_TECH, DEPARTMENT, True),
        (EMPLOYEE, DEPARTMENT, False),
        # Responsable d'un autre pôle, simple membre de celui-ci.
        (OTHER_HEAD_IN_TECH, DEPARTMENT, False),
        (EMPLOYEE, COMPANY, False),
        (HEAD, COMPANY, True),
        (PRESIDENT, COMPANY, True),
        (FOUNDER, COMPANY, False),
    ],
)
def test_who_pins_in_a_channel(person: Person, team: Team, allowed: bool) -> None:
    assert may_pin(person, Conversation("channel", team=team)).allowed is allowed


def test_every_participant_pins_in_a_group() -> None:
    group = Conversation("group", participants=frozenset({OUTSIDER.id}))
    assert may_pin(OUTSIDER, group).allowed


def test_a_closed_department_is_read_only() -> None:
    channel = Conversation("channel", team=Team("department", department=TECH, active=False))
    assert may_read(EMPLOYEE, channel)
    assert not may_write(EMPLOYEE, channel).allowed


@pytest.mark.parametrize(
    ("author", "reporter", "expected"),
    [
        (EMPLOYEE, BOTH, {PRESIDENT.id}),
        (PRESIDENT, EMPLOYEE, {FOUNDER.id}),
        (EMPLOYEE, PRESIDENT, {FOUNDER.id}),
        (FOUNDER, EMPLOYEE, {PRESIDENT.id}),
        # Le Président et le seul fondateur sont concernés : personne, jamais un traitant imposé.
        (PRESIDENT, FOUNDER, set()),
    ],
)
def test_who_handles_a_report(author: Person, reporter: Person, expected: set[uuid.UUID]) -> None:
    people = [EMPLOYEE, BOTH, PRESIDENT, FOUNDER, ADMIN, HEAD]
    assert report_handlers(people, author=author.id, reporter=reporter.id) == expected


def test_without_president_a_founder_handles_the_report() -> None:
    assert report_handlers([EMPLOYEE, FOUNDER], author=EMPLOYEE.id, reporter=BOTH.id) == {
        FOUNDER.id
    }


@pytest.mark.parametrize(
    ("kind", "same", "allowed"),
    [
        ("channel", False, True),
        ("channel", True, True),
        # Porteur, 22/12/2026 : un message privé ou de groupe ne sort pas de sa conversation.
        ("direct", False, False),
        ("direct", True, True),
        ("group", False, False),
        ("group", True, True),
    ],
)
def test_what_may_be_forwarded(kind: str, same: bool, allowed: bool) -> None:
    source = Conversation(kind=kind, participants=frozenset({EMPLOYEE.id}))
    assert may_forward(source, same=same).allowed is allowed


@pytest.mark.parametrize(
    ("kind", "allowed"), [("channel", True), ("group", False), ("direct", False)]
)
def test_threads_belong_to_channels(kind: str, allowed: bool) -> None:
    assert may_open_thread(Conversation(kind=kind)).allowed is allowed


def test_a_poll_is_closed_by_its_author_alone() -> None:
    assert may_close_poll(EMPLOYEE, author=EMPLOYEE.id).allowed
    assert not may_close_poll(PRESIDENT, author=EMPLOYEE.id).allowed


@pytest.mark.parametrize(
    ("minutes", "late"), [(-5, False), (0, False), (59, False), (60, False), (61, True)]
)
def test_a_planned_message_waits_for_its_author_after_an_hour(minutes: int, late: bool) -> None:
    planned = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)
    assert too_late(planned, planned + timedelta(minutes=minutes)) is late


# --- Étape F0 (#207) ---


@pytest.mark.parametrize(
    ("names", "label"),
    [
        ([], "Groupe"),
        (["Prisca"], "Prisca"),
        (["Prisca", "Yannick", "Hortense"], "Prisca, Yannick, Hortense"),
        (["Prisca", "Yannick", "Hortense", "Rachelle"], "Prisca, Yannick, Hortense et 1 autre"),
        (["Prisca", "Yannick", "Hortense", "R", "S"], "Prisca, Yannick, Hortense et 2 autres"),
    ],
)
def test_a_group_without_name_shows_first_names(names: list[str], label: str) -> None:
    assert policy.group_label(names) == label


@pytest.mark.parametrize(
    ("kind", "role", "present", "allowed"),
    [
        ("direct", "employee", True, True),
        ("direct", "employee", False, False),
        ("direct", policy.SHAREHOLDER, True, False),
        ("group", "employee", True, False),
    ],
)
def test_who_extends_a_conversation(kind: str, role: str, present: bool, allowed: bool) -> None:
    person = policy.Person(roles=frozenset({role}))
    row = policy.Conversation(kind, frozenset({person.id}) if present else frozenset())
    assert policy.may_extend(person, row).allowed is allowed


@pytest.mark.parametrize(
    ("kind", "present", "hidden_until", "allowed"),
    [
        ("group", True, 0, True),
        # Arrivée sans l'historique, départ, ou autre conversation.
        ("group", True, 12, False),
        ("group", False, 0, False),
        ("direct", True, 0, False),
    ],
)
def test_who_reads_a_shared_history(
    kind: str, present: bool, hidden_until: int, allowed: bool
) -> None:
    person = policy.Person(roles=frozenset({"employee"}))
    row = policy.Conversation(kind, frozenset({person.id}) if present else frozenset())
    assert policy.may_read_shared(person, row, hidden_until=hidden_until) is allowed
