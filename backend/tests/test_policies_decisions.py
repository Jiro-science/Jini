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
    eligible_confirmers,
    may_confirm,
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


# --- Qui peut confirmer ---

CONFIRMING = [
    # (cas, organisation, auteur de l'inscription, décision, confirmateurs attendus ; vide = bloqué)
    (
        "le Président inscrit, la finance confirme",
        FULL,
        PRESIDENT,
        appoint(EMPLOYEE, Function.DEPARTMENT_HEAD),
        {FINANCE.id},
    ),
    (
        "la finance inscrit, le Président confirme",
        FULL,
        FINANCE,
        grant(EMPLOYEE, Capacity.EXTERNAL_SHAREHOLDER),
        {PRESIDENT.id},
    ),
    (
        "deux membres de la finance : l'autre peut aussi confirmer",
        Organisation((PRESIDENT, FINANCE, FINANCE_2, EMPLOYEE)),
        FINANCE,
        appoint(EMPLOYEE, Function.DEPARTMENT_HEAD),
        {PRESIDENT.id, FINANCE_2.id},
    ),
    (
        "la personne nommée ne confirme pas (finance nommée Présidente)",
        FULL,
        PRESIDENT,
        appoint(FINANCE, Function.PRESIDENT),
        set(),
    ),
    (
        "la personne nommée ne confirme pas : l'autre membre de la finance confirme",
        Organisation((PRESIDENT, FINANCE, FINANCE_2)),
        PRESIDENT,
        appoint(FINANCE, Function.PRESIDENT),
        {FINANCE_2.id},
    ),
    (
        "fin de la présidence : la finance confirme",
        FULL,
        PRESIDENT,
        end(PRESIDENT, Function.PRESIDENT),
        {FINANCE.id},
    ),
    (
        "fin de la présidence inscrite par la finance : personne d'autre, bloqué",
        FULL,
        FINANCE,
        end(PRESIDENT, Function.PRESIDENT),
        set(),
    ),
    (
        "l'admin aussi membre de la finance ne confirme pas",
        Organisation((PRESIDENT, ADMIN_FINANCE, EMPLOYEE)),
        PRESIDENT,
        appoint(EMPLOYEE, Function.DEPARTMENT_HEAD),
        set(),
    ),
    (
        "seul le Président en place : personne pour confirmer, bloqué",
        Organisation((PRESIDENT, EMPLOYEE)),
        PRESIDENT,
        PLAIN,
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

    assert not may_confirm(FULL, PRESIDENT.id, record, PRESIDENT.id).allowed
    assert may_confirm(FULL, PRESIDENT.id, record, FINANCE.id).allowed
    assert not may_confirm(FULL, PRESIDENT.id, record, ADMIN.id).allowed
    assert not may_confirm(FULL, PRESIDENT.id, record, FOUNDER.id).allowed


@pytest.mark.parametrize(
    ("author", "allowed"), [(ADMIN, True), (PRESIDENT, False), (FINANCE, False), (EMPLOYEE, False)]
)
def test_only_the_tech_admin_registers_an_employee(author: Person, allowed: bool) -> None:
    """§5.4 : inscription d'un employé sans pouvoir, à la demande du Président ou de la RH."""
    assert may_register_employee(author).allowed is allowed
