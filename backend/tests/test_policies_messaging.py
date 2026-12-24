"""Messagerie : qui écrit à qui, crée, ajoute, lit, épingle et traite un signalement (SPEC §6.L,
RG-39 à RG-43). Tableaux de cas."""

import uuid
from dataclasses import replace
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
        (EMPLOYEE, True, True),
        (BOTH, True, True),
        # Seulement associé extérieur : on l'invite, il ne crée rien.
        (OUTSIDER, False, False),
        (NOBODY, False, False),
        (FOUNDER, True, True),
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
SHARED = Team(
    "shared",
    members=frozenset({EMPLOYEE.id, PRESIDENT.id, OUTSIDER.id, HEAD.id, NOBODY.id}),
    owners=frozenset({HEAD.id, OUTSIDER.id}),
)


@pytest.mark.parametrize(
    ("person", "company", "department", "shared"),
    [
        (EMPLOYEE, True, True, True),
        (BOTH, True, True, False),
        (HEAD, True, True, True),
        # Aucun rôle n'ouvre le canal d'un pôle dont on n'est pas membre.
        (PRESIDENT, True, False, True),
        (FOUNDER, True, False, False),
        # Un associé extérieur ne voit que l'équipe commune où on l'invite.
        (OUTSIDER, False, False, True),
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
        # Équipe commune : tout membre interne, sauf si les propriétaires se le réservent.
        (PRESIDENT, SHARED, True),
        (HEAD, SHARED, True),
        (EMPLOYEE, SHARED, True),
        (OUTSIDER, SHARED, False),
        (BOTH, SHARED, False),
        (EMPLOYEE, replace(SHARED, members_create=False), False),
        (PRESIDENT, replace(SHARED, members_create=False), False),
        (HEAD, replace(SHARED, members_create=False), True),
        (HEAD, replace(SHARED, closed=True), False),
        (PRESIDENT, COMPANY, False),
        (HEAD, Team("department", department=TECH, active=False), False),
    ],
)
def test_who_adds_a_channel(person: Person, team: Team, allowed: bool) -> None:
    for private in (False, True):
        assert may_create_channel(person, team, private=private).allowed is allowed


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
        ("private", False, False),
        ("private", True, True),
    ],
)
def test_what_may_be_forwarded(kind: str, same: bool, allowed: bool) -> None:
    source = Conversation(kind=kind, participants=frozenset({EMPLOYEE.id}))
    assert may_forward(source, same=same).allowed is allowed


@pytest.mark.parametrize(
    ("person", "team", "allowed"),
    [
        # Les propriétaires, déduits compris ; pas la direction d'un autre pôle.
        (HEAD, DEPARTMENT, True),
        (FINANCE_OF_TECH, DEPARTMENT, True),
        (OTHER_HEAD_IN_TECH, DEPARTMENT, False),
        (EMPLOYEE, DEPARTMENT, False),
        (PRESIDENT, COMPANY, True),
        (EMPLOYEE, COMPANY, False),
        (FOUNDER, COMPANY, False),
    ],
)
def test_who_publishes_a_banner_in_a_channel(person: Person, team: Team, allowed: bool) -> None:
    channel = Conversation("channel", team=team)
    assert policy.may_banner(person, channel).allowed is allowed
    # Un propriétaire retire celui d'un autre ; un membre, seulement le sien.
    assert policy.may_remove_banner(person, channel, author=uuid.uuid4()).allowed is allowed
    assert policy.may_remove_banner(person, channel, author=person.id).allowed


@pytest.mark.parametrize(("kind", "allowed"), [("group", True), ("direct", False)])
def test_every_member_of_a_group_publishes_a_banner(kind: str, allowed: bool) -> None:
    conversation = Conversation(kind, participants=frozenset({OUTSIDER.id, EMPLOYEE.id}))
    assert policy.may_banner(OUTSIDER, conversation).allowed is allowed
    # Hors de la conversation, personne, même le Président.
    assert not policy.may_banner(PRESIDENT, conversation).allowed
    assert not policy.may_remove_banner(PRESIDENT, conversation, author=PRESIDENT.id).allowed
    assert not policy.may_remove_banner(EMPLOYEE, conversation, author=OUTSIDER.id).allowed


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


# --- Étape F2 (#209) : propriétaires, canaux privés, mentions de tous ---


@pytest.mark.parametrize(
    ("person", "team", "owner", "manages"),
    [
        (HEAD, SHARED, True, True),
        (EMPLOYEE, SHARED, False, False),
        # Ni le Président ni un associé extérieur nommé par erreur.
        (PRESIDENT, SHARED, False, False),
        (OUTSIDER, SHARED, False, False),
        # Propriétaires déduits : jamais gérée à la main.
        (HEAD, DEPARTMENT, True, False),
        (FINANCE_OF_TECH, DEPARTMENT, True, False),
        (OTHER_HEAD_IN_TECH, DEPARTMENT, False, False),
        (EMPLOYEE, DEPARTMENT, False, False),
        # La direction n'ouvre pas l'équipe d'un pôle où elle n'est pas (RG-39).
        (PRESIDENT, DEPARTMENT, False, False),
        (PRESIDENT, COMPANY, True, False),
        (HEAD, COMPANY, True, False),
        (FOUNDER, COMPANY, False, False),
    ],
)
def test_who_owns_and_manages_a_team(
    person: Person, team: Team, owner: bool, manages: bool
) -> None:
    assert policy.owns_team(person, team) is owner
    assert policy.may_manage_team(person, team).allowed is manages


@pytest.mark.parametrize(
    ("person", "rule", "kind", "allowed"),
    [
        (ADMIN, None, "shared", True),
        (ADMIN, "everyone", "shared", False),
        (ADMIN, None, "department", False),
        (ADMIN, None, "company", False),
        (PRESIDENT, None, "shared", False),
        (FOUNDER, None, "shared", False),
        (EMPLOYEE, None, "shared", False),
    ],
)
def test_who_administers_a_team(person: Person, rule: str | None, kind: str, allowed: bool) -> None:
    """Membre ou non (ADR-0062) ; jamais pour s'y ajouter."""
    team = Team(kind, rule=rule)
    assert policy.may_administer_team(person, team).allowed is allowed
    assert not policy.may_administer_member(person, person.id).allowed
    assert policy.may_administer_member(person, uuid.uuid4()).allowed


def test_the_last_owner_does_not_step_down() -> None:
    one, two = uuid.uuid4(), uuid.uuid4()
    assert not policy.may_step_down(one, frozenset({one})).allowed
    assert policy.may_step_down(one, frozenset({one, two})).allowed
    assert policy.may_step_down(two, frozenset({one})).allowed
    assert not policy.may_be_owner(OUTSIDER).allowed
    assert policy.may_be_owner(BOTH).allowed
    assert policy.next_owners([EMPLOYEE, FOUNDER, PRESIDENT]) == {PRESIDENT.id}
    assert policy.next_owners([EMPLOYEE, FOUNDER]) == frozenset()


PRIVATE = Conversation(
    "private",
    participants=frozenset({EMPLOYEE.id, OUTSIDER.id, BOTH.id}),
    team=SHARED,
    owners=frozenset({EMPLOYEE.id}),
)


@pytest.mark.parametrize(
    ("person", "reads", "changes", "closes"),
    [
        (EMPLOYEE, True, True, True),
        (OUTSIDER, True, False, False),
        # Propriétaire de l'équipe : ferme le canal sans le lire (RG-43).
        (HEAD, False, False, True),
        # Membre de l'équipe, pas du canal ; puis invité au canal, mais sorti de l'équipe.
        (PRESIDENT, False, False, False),
        (BOTH, False, False, False),
        (FOUNDER, False, False, False),
    ],
)
def test_a_private_channel_belongs_to_its_members(
    person: Person, reads: bool, changes: bool, closes: bool
) -> None:
    assert may_read(person, PRIVATE) is reads
    assert may_write(person, PRIVATE).allowed is reads
    assert may_change_participants(person, PRIVATE).allowed is changes
    assert policy.may_close_channel(person, PRIVATE).allowed is closes
    assert may_pin(person, PRIVATE).allowed is (reads and person in (EMPLOYEE,))
    assert policy.may_banner(person, PRIVATE).allowed is (reads and person in (EMPLOYEE,))


def test_what_is_closed_is_read_only() -> None:
    for closed in (
        Conversation("channel", team=replace(SHARED, closed=True)),
        Conversation("channel", team=SHARED, closed=True),
        replace(PRIVATE, closed=True),
    ):
        assert may_read(EMPLOYEE, closed)
        assert not may_write(EMPLOYEE, closed).allowed
    # « Général » ne se ferme pas ; dans une équipe fermée, on rouvre d'abord l'équipe.
    general = Conversation("channel", team=SHARED, general=True)
    assert not policy.may_close_channel(HEAD, general).allowed
    shut = Conversation("channel", team=replace(SHARED, closed=True))
    assert not policy.may_close_channel(HEAD, shut).allowed
    assert not policy.may_close_channel(EMPLOYEE, Conversation("channel", team=SHARED)).allowed


def test_the_oldest_internal_member_inherits_a_private_channel() -> None:
    assert policy.channel_heir([OUTSIDER, BOTH, EMPLOYEE]) == BOTH.id
    assert policy.channel_heir([OUTSIDER]) is None
    assert policy.channel_heir([]) is None


GROUP = Conversation("group", participants=frozenset({EMPLOYEE.id, OUTSIDER.id}))
RESERVED = replace(SHARED, members_call=False)


@pytest.mark.parametrize(
    ("person", "conversation", "allowed"),
    [
        (EMPLOYEE, GROUP, {"all"}),
        (OUTSIDER, GROUP, {"all"}),
        (PRESIDENT, GROUP, set()),
        (EMPLOYEE, Conversation("direct", participants=frozenset({EMPLOYEE.id})), set()),
        (EMPLOYEE, Conversation("channel", team=SHARED), {"channel", "team"}),
        (EMPLOYEE, Conversation("channel", team=RESERVED), set()),
        (HEAD, Conversation("channel", team=RESERVED), {"channel", "team"}),
        (EMPLOYEE, Conversation("channel", team=DEPARTMENT), set()),
        (HEAD, Conversation("channel", team=DEPARTMENT), {"channel", "team"}),
        (EMPLOYEE, Conversation("channel", team=COMPANY), set()),
        (PRESIDENT, Conversation("channel", team=COMPANY), {"channel", "team"}),
        # Canal privé : @canal seulement, et seulement pour ses membres.
        (EMPLOYEE, PRIVATE, {"channel"}),
        (OUTSIDER, replace(PRIVATE, team=RESERVED), set()),
        (EMPLOYEE, replace(PRIVATE, team=RESERVED), {"channel"}),
        (HEAD, PRIVATE, set()),
    ],
)
def test_who_calls_everyone(person: Person, conversation: Conversation, allowed: set[str]) -> None:
    found = {w for w in policy.CALLS if policy.may_call(person, conversation, w).allowed}
    assert found == allowed


@pytest.mark.parametrize(
    ("level", "hidden", "nothing", "replied", "called", "named"),
    [
        ("all", False, True, True, True, True),
        ("mentions", False, False, True, True, True),
        ("none", False, False, False, False, False),
        # Masqué : seulement une mention en personne.
        ("all", True, False, False, False, True),
        ("mentions", True, False, False, False, True),
        ("none", True, False, False, False, False),
    ],
)
def test_when_a_device_rings(
    level: str, hidden: bool, nothing: bool, replied: bool, called: bool, named: bool
) -> None:
    def rings(**why: bool) -> bool:
        return policy.notified(level, hidden=hidden, **{"named": False, **why})

    assert [rings(), rings(replied=True), rings(called=True), rings(named=True)] == [
        nothing,
        replied,
        called,
        named,
    ]


def test_a_blocked_account_keeps_its_place_until_it_leaves_the_team() -> None:
    """Rôles en cours, compte bloqué ou non : seule la sortie de l'équipe compte."""
    dept = uuid.uuid4()
    inside = who("employee", dept=dept)
    nobody = who()
    owned = policy.Team(kind="shared", members=frozenset({nobody.id}))
    of_department = policy.Team(kind="department", department=dept)
    of_company = policy.Team(kind="company")
    assert policy.keeps_place(nobody, owned) and not policy.keeps_place(inside, owned)
    assert policy.keeps_place(inside, of_department)
    assert not policy.keeps_place(who("employee", dept=uuid.uuid4()), of_department)
    assert not policy.keeps_place(nobody, of_department)
    assert policy.keeps_place(inside, of_company)
    assert not policy.keeps_place(who("external_shareholder"), of_company)


def test_only_the_pair_opens_its_history() -> None:
    one, two, third = who("employee"), who("finance"), who("founder", "president")
    pair = [one.id, two.id]
    assert [policy.may_open_shared(p, pair).allowed for p in (one, two, third)] == [
        True,
        True,
        False,
    ]


def test_creations_stop_at_the_limit() -> None:
    assert [policy.may_create_more(n, 20).allowed for n in (0, 19, 20)] == [True, True, False]


# --- Équipes automatiques (ADR-0056, RG-44) ---

TOP_MANAGER = who("general_manager")
FINANCE = who("finance")
HEAD_AND_PARTNER = who("department_head", "founder", dept=TECH, heads=True)


@pytest.mark.parametrize(
    ("person", "entered"),
    [
        (EMPLOYEE, {"everyone", "employees", "departments"}),
        (BOTH, {"everyone", "employees", "shareholders", "departments"}),
        (who("employee", dept=FINANCE_DEPT), {"everyone", "employees"}),
        # Un fondateur, même sans fonction, compte parmi les employés et les associés.
        (FOUNDER, {"everyone", "employees", "shareholders"}),
        # Seulement associé extérieur : ni « employés », ni un pôle.
        (OUTSIDER, {"everyone", "shareholders"}),
        (who("external_shareholder", dept=TECH), {"everyone", "shareholders"}),
        (PRESIDENT, {"everyone", "employees"}),
        (NOBODY, set()),
    ],
)
def test_who_enters_by_the_rule(person: Person, entered: set[str]) -> None:
    for rule in policy.RULES:
        departments = frozenset({TECH}) if rule == "departments" else frozenset()
        team = Team("shared", rule=rule, departments=departments)
        assert in_team(person, team) is (rule in entered), rule
        # Une trace d'entrée ne donne aucun droit ; un ajout à la main, si.
        traced = Team("shared", rule=rule, departments=departments, recorded=frozenset({person.id}))
        assert in_team(person, traced) is (rule in entered), rule
        added = Team("shared", rule=rule, departments=departments, members=frozenset({person.id}))
        assert in_team(person, added) is person.member, rule


@pytest.mark.parametrize(
    ("person", "company", "own", "other"),
    [
        (PRESIDENT, True, True, True),
        (TOP_MANAGER, True, True, True),
        (FINANCE, True, True, True),
        # Un responsable : son pôle, et rien d'autre.
        (HEAD, False, True, False),
        (HEAD_AND_PARTNER, False, True, False),
        (FOUNDER, False, False, False),
        (EMPLOYEE, False, False, False),
        (ADMIN, False, False, False),
        (OUTSIDER, False, False, False),
    ],
)
def test_who_sets_a_rule(person: Person, company: bool, own: bool, other: bool) -> None:
    for rule in ("everyone", "employees", "shareholders"):
        assert policy.may_set_rule(person, rule, ()).allowed is company
        assert not policy.may_set_rule(person, rule, {TECH}).allowed
    assert policy.may_set_rule(person, "departments", {TECH}).allowed is own
    assert policy.may_set_rule(person, "departments", {FINANCE_DEPT}).allowed is other
    assert policy.may_set_rule(person, "departments", {TECH, FINANCE_DEPT}).allowed is other
    assert not policy.may_set_rule(person, "departments", ()).allowed
    assert not policy.may_set_rule(person, "unknown", ()).allowed


def test_changing_the_mode_needs_the_team_and_both_rules() -> None:
    def team(rule: str | None, *owners: Person) -> Team:
        ids = frozenset(p.id for p in owners)
        return Team("shared", rule=rule, members=ids, owners=ids)

    assert policy.may_change_rule(PRESIDENT, team(None, PRESIDENT), "everyone").allowed
    assert policy.may_change_rule(PRESIDENT, team("everyone", PRESIDENT), None).allowed
    # La direction, sans être propriétaire.
    assert not policy.may_change_rule(PRESIDENT, team("everyone", EMPLOYEE), None).allowed
    # Un responsable ne défait pas une règle qu'il n'aurait pas pu poser.
    assert not policy.may_change_rule(HEAD, team("employees", HEAD), None).allowed
    assert not policy.may_change_rule(HEAD, team("employees", HEAD), "departments", {TECH}).allowed
    assert policy.may_change_rule(HEAD, team(None, HEAD), "departments", {TECH}).allowed
    # Une équipe manuelle le reste entre les mains de ses propriétaires.
    assert policy.may_change_rule(EMPLOYEE, team(None, EMPLOYEE), None).allowed
    assert not policy.may_change_rule(EMPLOYEE, team(None, EMPLOYEE), "employees").allowed
    # Les équipes créées par Jini gardent la leur.
    assert not policy.may_change_rule(PRESIDENT, COMPANY, "everyone").allowed


@pytest.mark.parametrize("team", [COMPANY, DEPARTMENT, Team("shared", rule="employees")])
def test_an_excluded_person_stays_out(team: Team) -> None:
    out = replace(team, excluded=frozenset({EMPLOYEE.id}), members=frozenset({EMPLOYEE.id}))
    assert in_team(EMPLOYEE, team) and not in_team(EMPLOYEE, out)
    assert not policy.keeps_place(EMPLOYEE, out)
    assert not policy.may_join_team(EMPLOYEE, out).allowed
    assert not policy.may_be_removed(EMPLOYEE, team).allowed


@pytest.mark.parametrize(
    ("person", "allowed"),
    [
        (PRESIDENT, True),
        (TOP_MANAGER, True),
        (FINANCE, True),
        (HEAD, False),
        (FOUNDER, False),
        (ADMIN, False),
        (EMPLOYEE, False),
        (OUTSIDER, False),
    ],
)
def test_only_the_direction_excludes(person: Person, allowed: bool) -> None:
    team = Team("shared", rule="everyone", owners=frozenset({person.id}))
    assert policy.may_exclude(person, team).allowed is allowed
    # Il faut être de l'équipe (RG-39), et jamais pour soi.
    assert not policy.may_exclude(person, SHARED_BY_NOBODY).allowed
    assert not policy.may_be_excluded(person, person, team).allowed


SHARED_BY_NOBODY = Team("shared")


def test_exclusion_is_only_for_who_the_rule_places() -> None:
    by_hand = Team("shared", rule="shareholders", members=frozenset({EMPLOYEE.id}))
    assert not policy.may_be_excluded(EMPLOYEE, PRESIDENT, by_hand).allowed
    assert policy.may_be_removed(EMPLOYEE, by_hand).allowed
    assert policy.may_be_excluded(OUTSIDER, PRESIDENT, by_hand).allowed
    manual = Team("shared", members=frozenset({EMPLOYEE.id}))
    assert not policy.may_be_excluded(EMPLOYEE, PRESIDENT, manual).allowed


@pytest.mark.parametrize("rule", ["everyone", "employees", "shareholders"])
def test_nobody_excludes_the_president(rule: str) -> None:
    president = replace(PRESIDENT, roles=PRESIDENT.roles | {"external_shareholder"})
    team = Team("shared", rule=rule, owners=frozenset({FINANCE.id}))
    for by in (FINANCE, TOP_MANAGER, replace(PRESIDENT, id=uuid.uuid4())):
        assert not policy.may_be_excluded(president, by, team).allowed


def test_a_channel_name_is_used_once_unless_hidden() -> None:
    team = Team("shared", members=frozenset({EMPLOYEE.id, HEAD.id}), owners=frozenset({HEAD.id}))
    public = policy.Conversation("channel", frozenset(), team=team)
    hidden = policy.Conversation("private", frozenset({HEAD.id}), team=team)
    for name in ("Projets", "  projets ", "PROJETS"):
        assert not policy.may_name_channel(EMPLOYEE, name, [("Projets", public)]).allowed
    assert policy.may_name_channel(EMPLOYEE, "Projets 2", [("Projets", public)]).allowed
    # Le canal privé des autres ne se devine pas (RG-43) ; un propriétaire en connaît le nom.
    assert policy.may_name_channel(EMPLOYEE, "Projets", [("Projets", hidden)]).allowed
    assert not policy.may_name_channel(HEAD, "Projets", [("Projets", hidden)]).allowed
