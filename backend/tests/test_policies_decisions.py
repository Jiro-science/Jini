"""Registre des décisions : inscription et confirmation (§5.4, §5.1, ADR-0017), tableaux de cas.

Le pouvoir ne s'attribue pas dans Jini : une décision votée hors de l'outil est inscrite par le
Président ou la finance, confirmée par une autre de ces personnes, et les fonctions et qualités
qu'elle prévoit en découlent. Changer une règle = modifier ce tableau (D24).
"""

import uuid

import pytest

from jini.policies.decisions import (
    Capacity,
    DecisionRecord,
    Effect,
    EffectKind,
    Function,
    Organisation,
    Person,
    alerts_founders,
    confirmation_required,
    eligible_confirmers,
    may_confirm,
    may_move_employee,
    may_record,
    may_register_employee,
)


def person(n: int, *functions: Function, capacities: frozenset[Capacity] = frozenset()) -> Person:
    return Person(uuid.UUID(int=n), frozenset(functions), capacities)


ADMIN = person(1, Function.TECH_ADMIN)
PRESIDENT = person(2, Function.PRESIDENT, capacities=frozenset({Capacity.FOUNDER}))
FINANCE = person(3, Function.FINANCE)
FINANCE_2 = person(4, Function.FINANCE)
EMPLOYEE = person(5, Function.EMPLOYEE)
FOUNDER = person(6, capacities=frozenset({Capacity.FOUNDER}))
ADMIN_FINANCE = person(7, Function.TECH_ADMIN, Function.FINANCE)
FOUNDER_2 = person(9, capacities=frozenset({Capacity.FOUNDER}))
ADMIN_FOUNDER = person(10, Function.TECH_ADMIN, capacities=frozenset({Capacity.FOUNDER}))
PRESIDENT_NOT_FOUNDER = person(11, Function.PRESIDENT)
FULL = Organisation((ADMIN, PRESIDENT, FINANCE, EMPLOYEE, FOUNDER))


def appoint(target: Person, function: Function) -> DecisionRecord:
    return DecisionRecord((Effect(EffectKind.APPOINT, target.id, function=function),))


def end(target: Person, function: Function) -> DecisionRecord:
    return DecisionRecord((Effect(EffectKind.END_FUNCTION, target.id, function=function),))


def grant(target: Person, capacity: Capacity) -> DecisionRecord:
    return DecisionRecord((Effect(EffectKind.GRANT_CAPACITY, target.id, capacity=capacity),))


PLAIN = DecisionRecord(())  # décision sans nomination (prix de référence, dividende…)

# --- Qui peut inscrire une décision ---

RECORDING = [
    (
        "le Président inscrit une nomination",
        PRESIDENT,
        appoint(EMPLOYEE, Function.DEPARTMENT_HEAD),
        True,
    ),
    (
        "la finance inscrit une nomination",
        FINANCE,
        appoint(EMPLOYEE, Function.DEPARTMENT_HEAD),
        True,
    ),
    (
        "la finance inscrit une qualité",
        FINANCE,
        grant(EMPLOYEE, Capacity.EXTERNAL_SHAREHOLDER),
        True,
    ),
    ("le Président inscrit une décision sans nomination", PRESIDENT, PLAIN, True),
    ("l'administrateur technique n'inscrit pas", ADMIN, appoint(EMPLOYEE, Function.FINANCE), False),
    (
        "l'admin aussi membre de la finance n'inscrit pas non plus",
        ADMIN_FINANCE,
        appoint(EMPLOYEE, Function.FINANCE),
        False,
    ),
    ("un employé n'inscrit pas", EMPLOYEE, PLAIN, False),
    ("un fondateur seul n'inscrit pas", FOUNDER, PLAIN, False),
    (
        "un fondateur inscrit la nomination du Président",
        FOUNDER,
        appoint(EMPLOYEE, Function.PRESIDENT),
        True,
    ),
    (
        "un fondateur inscrit sa propre nomination",
        FOUNDER,
        appoint(FOUNDER, Function.PRESIDENT),
        True,
    ),
    (
        "un fondateur inscrit la fin de la présidence",
        FOUNDER,
        end(PRESIDENT, Function.PRESIDENT),
        True,
    ),
    (
        "un Président non fondateur n'inscrit pas la présidence",
        PRESIDENT_NOT_FOUNDER,
        appoint(PRESIDENT_NOT_FOUNDER, Function.PRESIDENT),
        False,
    ),
    (
        "la finance n'inscrit pas la nomination du Président",
        FINANCE,
        appoint(FOUNDER, Function.PRESIDENT),
        False,
    ),
    (
        "un admin fondateur n'inscrit pas la présidence",
        ADMIN_FOUNDER,
        appoint(EMPLOYEE, Function.PRESIDENT),
        False,
    ),
    (
        "un fondateur n'inscrit pas une autre nomination",
        FOUNDER,
        appoint(EMPLOYEE, Function.FINANCE),
        False,
    ),
    (
        "un fondateur inscrit un changement de droits seul",
        FOUNDER,
        DecisionRecord((), changes_rights=True),
        True,
    ),
    (
        "red team H1 : pas de nomination glissée dans un changement de droits",
        FOUNDER,
        DecisionRecord(appoint(EMPLOYEE, Function.FINANCE).effects, changes_rights=True),
        False,
    ),
    (
        "red team H1 : pas de qualité de fondateur glissée dans un changement de droits",
        FOUNDER,
        DecisionRecord(grant(EMPLOYEE, Capacity.FOUNDER).effects, changes_rights=True),
        False,
    ),
    (
        "red team H1 : pas de nomination glissée avec la présidence",
        FOUNDER,
        DecisionRecord(
            appoint(FOUNDER_2, Function.PRESIDENT).effects
            + appoint(EMPLOYEE, Function.FINANCE).effects
        ),
        False,
    ),
    (
        "le Président inscrit une nomination avec un changement de droits",
        PRESIDENT,
        DecisionRecord(appoint(EMPLOYEE, Function.FINANCE).effects, changes_rights=True),
        True,
    ),
    (
        "une décision ne nomme pas un administrateur technique",
        PRESIDENT,
        appoint(EMPLOYEE, Function.TECH_ADMIN),
        False,
    ),
    (
        "une nomination précise la fonction",
        PRESIDENT,
        DecisionRecord((Effect(EffectKind.APPOINT, EMPLOYEE.id),)),
        False,
    ),
    (
        "une qualité précise laquelle",
        PRESIDENT,
        DecisionRecord((Effect(EffectKind.GRANT_CAPACITY, EMPLOYEE.id),)),
        False,
    ),
]


@pytest.mark.parametrize(
    ("case", "author", "record", "allowed"), RECORDING, ids=[r[0] for r in RECORDING]
)
def test_who_may_record(case: str, author: Person, record: DecisionRecord, allowed: bool) -> None:
    assert may_record(author, record).allowed is allowed


# --- Confirmation : jamais pour le Président, toujours par le Président pour la finance ---

DIRECT = [
    # (cas, organisation, auteur de l'inscription, décision, confirmation exigée)
    (
        "le Président nomme : effet direct",
        FULL,
        PRESIDENT,
        appoint(EMPLOYEE, Function.FINANCE),
        False,
    ),
    (
        "la présidence : toujours confirmée, même inscrite par le Président fondateur",
        FULL,
        PRESIDENT,
        appoint(PRESIDENT, Function.PRESIDENT),
        True,
    ),
    ("le Président inscrit sans nomination : effet direct", FULL, PRESIDENT, PLAIN, False),
    (
        "la finance inscrit : confirmation exigée",
        FULL,
        FINANCE,
        appoint(EMPLOYEE, Function.DEPARTMENT_HEAD),
        True,
    ),
]


@pytest.mark.parametrize(
    ("case", "organisation", "recorder", "record", "required"), DIRECT, ids=[d[0] for d in DIRECT]
)
def test_president_decisions_take_effect_directly(
    case: str, organisation: Organisation, recorder: Person, record: DecisionRecord, required: bool
) -> None:
    assert confirmation_required(organisation, recorder.id, record) is required


CONFIRMING = [
    # (cas, organisation, auteur de l'inscription, décision, confirmateurs attendus ; vide = bloqué)
    (
        "la finance inscrit, le Président confirme",
        FULL,
        FINANCE,
        grant(EMPLOYEE, Capacity.EXTERNAL_SHAREHOLDER),
        {PRESIDENT.id},
    ),
    (
        "deux membres de la finance : seul le Président confirme",
        Organisation((PRESIDENT, FINANCE, FINANCE_2, EMPLOYEE)),
        FINANCE,
        appoint(EMPLOYEE, Function.DEPARTMENT_HEAD),
        {PRESIDENT.id},
    ),
    (
        "présidence : un autre fondateur confirme",
        Organisation((PRESIDENT, FOUNDER, FOUNDER_2, EMPLOYEE)),
        FOUNDER,
        appoint(EMPLOYEE, Function.PRESIDENT),
        {PRESIDENT.id, FOUNDER_2.id},
    ),
    (
        "présidence : le fondateur qui s'inscrit ne se confirme pas",
        Organisation((FOUNDER, FOUNDER_2, EMPLOYEE)),
        FOUNDER,
        appoint(FOUNDER, Function.PRESIDENT),
        {FOUNDER_2.id},
    ),
    (
        "présidence : le fondateur nommé ne confirme pas",
        Organisation((FOUNDER, FOUNDER_2, EMPLOYEE)),
        FOUNDER,
        appoint(FOUNDER_2, Function.PRESIDENT),
        set(),
    ),
    (
        "fin de la présidence : le Président visé ne confirme pas",
        Organisation((PRESIDENT, FOUNDER, FOUNDER_2)),
        FOUNDER,
        end(PRESIDENT, Function.PRESIDENT),
        {FOUNDER_2.id},
    ),
    (
        "présidence : un admin fondateur ne confirme pas",
        Organisation((FOUNDER, ADMIN_FOUNDER, EMPLOYEE)),
        FOUNDER,
        appoint(EMPLOYEE, Function.PRESIDENT),
        set(),
    ),
    (
        "présidence : un seul fondateur, bloqué",
        Organisation((FOUNDER, FINANCE, EMPLOYEE)),
        FOUNDER,
        appoint(FOUNDER, Function.PRESIDENT),
        set(),
    ),
    (
        "pas de Président : décision de la finance bloquée",
        Organisation((FINANCE, FINANCE_2, EMPLOYEE)),
        FINANCE,
        appoint(EMPLOYEE, Function.DEPARTMENT_HEAD),
        set(),
    ),
    (
        "un Président aussi administrateur technique ne confirme pas",
        Organisation((person(8, Function.PRESIDENT, Function.TECH_ADMIN), FINANCE, EMPLOYEE)),
        FINANCE,
        appoint(EMPLOYEE, Function.DEPARTMENT_HEAD),
        set(),
    ),
]


@pytest.mark.parametrize(
    ("case", "organisation", "recorder", "record", "expected"),
    CONFIRMING,
    ids=[c[0] for c in CONFIRMING],
)
def test_eligible_confirmers(
    case: str,
    organisation: Organisation,
    recorder: Person,
    record: DecisionRecord,
    expected: set[uuid.UUID],
) -> None:
    decision = eligible_confirmers(organisation, recorder.id, record)

    assert decision.eligible == frozenset(expected)
    # Personne d'éligible → blocage avec motif, jamais de confirmation automatique (§5.1).
    assert decision.allowed is bool(expected)
    if not expected:
        assert decision.reason


def test_nobody_confirms_their_own_recording() -> None:
    record = appoint(EMPLOYEE, Function.DEPARTMENT_HEAD)
    org = Organisation((PRESIDENT, FINANCE, FINANCE_2, ADMIN, FOUNDER, EMPLOYEE))

    assert may_confirm(org, FINANCE.id, record, PRESIDENT.id).allowed
    assert not may_confirm(org, FINANCE.id, record, FINANCE.id).allowed
    assert not may_confirm(org, FINANCE.id, record, FINANCE_2.id).allowed
    assert not may_confirm(org, FINANCE.id, record, ADMIN.id).allowed
    assert not may_confirm(org, FINANCE.id, record, FOUNDER.id).allowed


@pytest.mark.parametrize(
    ("author", "allowed"), [(ADMIN, True), (PRESIDENT, False), (FINANCE, False), (EMPLOYEE, False)]
)
def test_only_the_tech_admin_registers_an_employee(author: Person, allowed: bool) -> None:
    """§5.4 : inscription d'un employé sans pouvoir (ADR-0062)."""
    assert may_register_employee(author).allowed is allowed


@pytest.mark.parametrize(
    ("author", "person", "decided", "allowed"),
    [
        (ADMIN, EMPLOYEE, False, True),
        # Rattaché par une décision, ou dans plusieurs pôles : le registre.
        (ADMIN, EMPLOYEE, True, False),
        (ADMIN, FINANCE, False, False),
        (ADMIN, PRESIDENT, False, False),
        (ADMIN, person(90, Function.EMPLOYEE, Function.HR), False, False),
        (
            ADMIN,
            person(91, Function.EMPLOYEE, capacities=frozenset({Capacity.EXTERNAL_SHAREHOLDER})),
            False,
            False,
        ),
        (ADMIN, person(1, Function.EMPLOYEE), False, False),
        (PRESIDENT, EMPLOYEE, False, False),
        (EMPLOYEE, EMPLOYEE, False, False),
    ],
)
def test_who_moves_an_employee(
    author: Person, person: Person, decided: bool, allowed: bool
) -> None:
    assert may_move_employee(author, person, decided=decided).allowed is allowed


@pytest.mark.parametrize(
    ("case", "author", "record", "alerted"),
    [
        ("le Président se nomme finance", PRESIDENT, appoint(PRESIDENT, Function.FINANCE), True),
        (
            "le Président se donne fondateur",
            PRESIDENT_NOT_FOUNDER,
            grant(PRESIDENT_NOT_FOUNDER, Capacity.FOUNDER),
            True,
        ),
        ("la finance se nomme RH", FINANCE, appoint(FINANCE, Function.HR), True),
        ("un fondateur donné à quelqu'un", PRESIDENT, grant(EMPLOYEE, Capacity.FOUNDER), True),
        ("la finance confiée à un employé", PRESIDENT, appoint(EMPLOYEE, Function.FINANCE), True),
        ("fin de la fonction finance", PRESIDENT, end(FINANCE, Function.FINANCE), True),
        ("un employé nommé RH", PRESIDENT, appoint(EMPLOYEE, Function.HR), False),
        ("décision sans nomination", PRESIDENT, PLAIN, False),
    ],
)
def test_founders_are_alerted_on_self_appointment_and_sensitive_roles(
    case: str, author: Person, record: DecisionRecord, alerted: bool
) -> None:
    """Audit E4 (porteur, 22/12/2026) : l'effet reste immédiat, les fondateurs sont prévenus."""
    assert alerts_founders(author.id, record) is alerted, case
