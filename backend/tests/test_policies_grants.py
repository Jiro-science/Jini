"""Circuit §5.4 (pouvoirs et qualités) et principe commun §5.1 : tableaux de cas (couture 2).

Chaque ligne décrit l'organisation en place, l'auteur, l'opération et la décision attendue.
Changer un circuit = modifier ce tableau (D24).
"""

import uuid

import pytest

from jini.policies.grants import (
    Capacity,
    Function,
    GrantKind,
    GrantRequest,
    Organisation,
    Person,
    eligible_approvers,
    may_approve,
    may_propose,
    may_register_employee,
)

# Une petite organisation : chaque personne a un UUID stable pour lire les cas.
ADMIN = Person(uuid.UUID(int=1), frozenset({Function.TECH_ADMIN}))
PRESIDENT = Person(uuid.UUID(int=2), frozenset({Function.PRESIDENT}), frozenset({Capacity.FOUNDER}))
FINANCE = Person(uuid.UUID(int=3), frozenset({Function.FINANCE}))
FINANCE_2 = Person(uuid.UUID(int=4), frozenset({Function.FINANCE}))
EMPLOYEE = Person(uuid.UUID(int=5), frozenset({Function.EMPLOYEE}))
FOUNDER = Person(uuid.UUID(int=6), frozenset(), frozenset({Capacity.FOUNDER}))
HR = Person(uuid.UUID(int=7), frozenset({Function.HR}))
DECISION = uuid.UUID(int=99)

FULL = Organisation((ADMIN, PRESIDENT, FINANCE, EMPLOYEE, FOUNDER, HR))


def power(target: Person, function: Function = Function.FINANCE, end: bool = False) -> GrantRequest:
    kind = GrantKind.FUNCTION_END if end else GrantKind.POWER
    return GrantRequest(kind, target.id, function=function, decision_id=DECISION)


def president(target: Person, end: bool = False) -> GrantRequest:
    kind = GrantKind.FUNCTION_END if end else GrantKind.PRESIDENT_APPOINTMENT
    return GrantRequest(kind, target.id, function=Function.PRESIDENT, decision_id=DECISION)


def capacity(target: Person, value: Capacity = Capacity.EXTERNAL_SHAREHOLDER) -> GrantRequest:
    return GrantRequest(GrantKind.CAPACITY, target.id, capacity=value, decision_id=DECISION)


# --- Qui peut proposer ---

PROPOSALS = [
    # (cas, auteur, opération, autorisé)
    ("l'admin propose un pouvoir pour un employé", ADMIN, power(EMPLOYEE), True),
    ("l'admin propose une qualité", ADMIN, capacity(EMPLOYEE), True),
    ("l'admin propose la nomination du Président", ADMIN, president(FINANCE), True),
    ("l'admin propose la fin d'une fonction", ADMIN, power(FINANCE, end=True), True),
    ("le Président ne propose pas", PRESIDENT, power(EMPLOYEE), False),
    ("la finance ne propose pas", FINANCE, power(EMPLOYEE), False),
    ("l'admin ne s'attribue pas un pouvoir", ADMIN, power(ADMIN), False),
    ("l'admin ne s'attribue pas la présidence", ADMIN, president(ADMIN), False),
    ("l'admin ne s'attribue pas une qualité", ADMIN, capacity(ADMIN, Capacity.FOUNDER), False),
    (
        "sans décision liée, refusé",
        ADMIN,
        GrantRequest(GrantKind.POWER, EMPLOYEE.id, function=Function.FINANCE),
        False,
    ),
    (
        "un pouvoir doit être un pouvoir de validation",
        ADMIN,
        power(EMPLOYEE, Function.TECH_ADMIN),
        False,
    ),
]


@pytest.mark.parametrize(
    ("case", "author", "request_", "allowed"), PROPOSALS, ids=[p[0] for p in PROPOSALS]
)
def test_who_may_propose(case: str, author: Person, request_: GrantRequest, allowed: bool) -> None:
    assert may_propose(author, request_).allowed is allowed


# --- Qui peut valider ---

APPROVALS = [
    # (cas, organisation, auteur, opération, valideurs éligibles attendus ; vide = bloqué)
    ("pouvoir : le Président valide", FULL, ADMIN, power(EMPLOYEE), {PRESIDENT.id}),
    ("qualité : le Président valide", FULL, ADMIN, capacity(EMPLOYEE), {PRESIDENT.id}),
    (
        "fin de fonction : comme l'attribution",
        FULL,
        ADMIN,
        power(FINANCE, end=True),
        {PRESIDENT.id},
    ),
    ("nomination du Président : la finance valide", FULL, ADMIN, president(FOUNDER), {FINANCE.id}),
    (
        "nomination du Président : tous les membres de la finance",
        Organisation((ADMIN, PRESIDENT, FINANCE, FINANCE_2, FOUNDER)),
        ADMIN,
        president(FOUNDER),
        {FINANCE.id, FINANCE_2.id},
    ),
    (
        "fin de la présidence : la finance valide",
        FULL,
        ADMIN,
        president(PRESIDENT, end=True),
        {FINANCE.id},
    ),
    (
        "le bénéficiaire ne valide pas sa propre nomination (finance nommée Présidente)",
        FULL,
        ADMIN,
        president(FINANCE),
        set(),
    ),
    (
        "le bénéficiaire ne valide pas : l'autre membre de la finance valide",
        Organisation((ADMIN, PRESIDENT, FINANCE, FINANCE_2)),
        ADMIN,
        president(FINANCE),
        {FINANCE_2.id},
    ),
    (
        "le Président ne valide pas un pouvoir qui le vise",
        FULL,
        ADMIN,
        power(PRESIDENT, Function.GENERAL_MANAGER),
        set(),
    ),
    (
        "pas de Président : bloqué",
        Organisation((ADMIN, FINANCE, EMPLOYEE)),
        ADMIN,
        power(EMPLOYEE),
        set(),
    ),
    (
        "pas de finance : nomination du Président bloquée",
        Organisation((ADMIN, PRESIDENT, FOUNDER)),
        ADMIN,
        president(FOUNDER),
        set(),
    ),
    (
        "l'admin Président ne valide jamais (§5.4)",
        Organisation(
            (
                Person(uuid.UUID(int=8), frozenset({Function.TECH_ADMIN, Function.PRESIDENT})),
                EMPLOYEE,
            )
        ),
        uuid.UUID(int=1),
        power(EMPLOYEE),
        set(),
    ),
]


@pytest.mark.parametrize(
    ("case", "organisation", "author", "request_", "expected"),
    APPROVALS,
    ids=[a[0] for a in APPROVALS],
)
def test_eligible_approvers(
    case: str,
    organisation: Organisation,
    author: Person | uuid.UUID,
    request_: GrantRequest,
    expected: set[uuid.UUID],
) -> None:
    author_id = author.id if isinstance(author, Person) else author
    decision = eligible_approvers(organisation, author_id, request_)

    assert decision.eligible == frozenset(expected)
    # Personne d'éligible → blocage avec motif, jamais de validation automatique (§5.1).
    assert decision.allowed is bool(expected)
    if not expected:
        assert decision.reason


def test_nobody_approves_their_own_proposal() -> None:
    """§5.1 : même un Président qui serait aussi l'auteur ne valide pas."""
    org = Organisation((Person(uuid.UUID(int=9), frozenset({Function.PRESIDENT})), EMPLOYEE))
    request_ = power(EMPLOYEE)

    assert not may_approve(org, uuid.UUID(int=9), request_, uuid.UUID(int=9)).allowed


def test_only_an_eligible_person_may_approve() -> None:
    request_ = power(EMPLOYEE)

    assert may_approve(FULL, ADMIN.id, request_, PRESIDENT.id).allowed
    assert not may_approve(FULL, ADMIN.id, request_, FINANCE.id).allowed
    assert not may_approve(FULL, ADMIN.id, request_, ADMIN.id).allowed


@pytest.mark.parametrize(
    ("author", "allowed"), [(ADMIN, True), (PRESIDENT, False), (HR, False), (EMPLOYEE, False)]
)
def test_only_the_tech_admin_registers_an_employee(author: Person, allowed: bool) -> None:
    """§5.4 : inscription d'un employé sans pouvoir par l'administrateur technique, à la
    demande du Président ou de la fonction RH ; sans validation ni délai."""
    assert may_register_employee(author).allowed is allowed
