"""Réinitialisation des facteurs (ADR-0014, ADR-0052, #70) : tableaux de cas de qui ouvre, qui
confirme l'identité, qui exécute, et quand la demande est prête ou échue."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from jini.identity.roles import Capacity, Function
from jini.policies import factor_resets as policy


def _member(*roles: Function | Capacity) -> policy.Member:
    return policy.Member(
        id=uuid.uuid4(),
        functions=frozenset(r for r in roles if isinstance(r, Function)),
        capacities=frozenset(r for r in roles if isinstance(r, Capacity)),
    )


PRES = _member(Function.PRESIDENT)
FOUNDER_A = _member(Capacity.FOUNDER)
FOUNDER_B = _member(Capacity.FOUNDER)
FOUNDER_C = _member(Capacity.FOUNDER)
ADMIN = _member(Function.TECH_ADMIN)
ADMIN_2 = _member(Function.TECH_ADMIN)
ADMIN_FOUNDER = _member(Function.TECH_ADMIN, Capacity.FOUNDER)
ADMIN_PRES = _member(Function.TECH_ADMIN, Function.PRESIDENT)
EMPLOYEE = _member(Function.EMPLOYEE)
HR = _member(Function.HR)
FINANCE = _member(Function.FINANCE)
ASSOCIATE = _member(Capacity.EXTERNAL_SHAREHOLDER)
ORG = (PRES, FOUNDER_A, FOUNDER_B, ADMIN, ADMIN_2, EMPLOYEE, HR, FINANCE, ASSOCIATE)
AT = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)


def _reset(
    person: policy.Member,
    *confirmed: policy.Member,
    opened_by: policy.Member = ADMIN,
    executed: bool = False,
) -> policy.Reset:
    return policy.Reset(
        person=person,
        opened_by=opened_by.id,
        opened_at=AT,
        confirmed_by=frozenset(m.id for m in confirmed),
        executed=executed,
    )


@pytest.mark.parametrize(
    ("case", "opener", "person", "allowed"),
    [
        ("l'administrateur technique, pour un employé", ADMIN, EMPLOYEE, True),
        ("l'administrateur technique, pour un fondateur", ADMIN, FOUNDER_A, True),
        ("l'administrateur technique, pour un autre administrateur", ADMIN, ADMIN_2, True),
        ("jamais pour soi-même", ADMIN, ADMIN, False),
        ("le Président n'ouvre pas", PRES, EMPLOYEE, False),
        ("un fondateur n'ouvre pas", FOUNDER_A, EMPLOYEE, False),
        ("les RH n'ouvrent pas", HR, EMPLOYEE, False),
        ("un employé n'ouvre pas", EMPLOYEE, HR, False),
    ],
)
def test_who_opens_a_reset(
    case: str, opener: policy.Member, person: policy.Member, allowed: bool
) -> None:
    assert policy.may_open(opener, person).allowed is allowed, case


@pytest.mark.parametrize(
    ("case", "person", "needed"),
    [
        ("un employé : le Président seul", EMPLOYEE, 1),
        ("les RH (non sensible) : le Président seul", HR, 1),
        ("un associé extérieur : le Président seul", ASSOCIATE, 1),
        ("la finance (sensible) : deux fondateurs", FINANCE, 2),
        ("un fondateur (sensible) : deux fondateurs", FOUNDER_A, 2),
        ("un administrateur technique (sensible) : deux fondateurs", ADMIN_2, 2),
        ("le Président : deux fondateurs", PRES, 2),
    ],
)
def test_how_many_confirmations(case: str, person: policy.Member, needed: int) -> None:
    assert policy.needed(person) == needed, case


@pytest.mark.parametrize(
    ("case", "person", "organisation", "eligible"),
    [
        ("employé : le Président", EMPLOYEE, ORG, {PRES}),
        ("fondateur A : les autres fondateurs, pas lui", FOUNDER_A, (*ORG, FOUNDER_C),
         {FOUNDER_B, FOUNDER_C}),
        ("Président : les fondateurs", PRES, ORG, {FOUNDER_A, FOUNDER_B}),
        ("finance : les fondateurs, pas le Président", FINANCE, ORG, {FOUNDER_A, FOUNDER_B}),
        ("un fondateur administrateur ne confirme pas", FINANCE,
         (PRES, FOUNDER_A, FOUNDER_B, ADMIN_FOUNDER, ADMIN), {FOUNDER_A, FOUNDER_B}),
    ],
)  # fmt: skip
def test_who_may_confirm(
    case: str,
    person: policy.Member,
    organisation: tuple[policy.Member, ...],
    eligible: set[policy.Member],
) -> None:
    decision = policy.eligible_confirmers(person, ADMIN.id, organisation)
    assert decision.allowed, case
    assert decision.eligible == {m.id for m in eligible}, case


@pytest.mark.parametrize(
    ("case", "person", "organisation"),
    [
        ("employé, aucun Président", EMPLOYEE, (FOUNDER_A, FOUNDER_B, ADMIN)),
        ("employé, le Président est l'administrateur", EMPLOYEE, (ADMIN_PRES, FOUNDER_A)),
        ("fondateur A, un seul autre fondateur", FOUNDER_A, (PRES, FOUNDER_A, FOUNDER_B, ADMIN)),
        ("Président, un seul fondateur", PRES, (PRES, FOUNDER_A, ADMIN)),
        ("finance, l'autre fondateur est administrateur", FINANCE,
         (PRES, FOUNDER_A, ADMIN_FOUNDER, ADMIN)),
    ],
)  # fmt: skip
def test_nobody_eligible_blocks(
    case: str, person: policy.Member, organisation: tuple[policy.Member, ...]
) -> None:
    decision = policy.eligible_confirmers(person, ADMIN.id, organisation)
    assert not decision.allowed, case
    assert decision.reason, case


def test_the_opener_never_confirms_even_as_founder() -> None:
    """L'administrateur qui ouvre n'est jamais compté, même s'il est aussi fondateur."""
    org = (PRES, FOUNDER_A, FOUNDER_B, ADMIN_FOUNDER)
    decision = policy.eligible_confirmers(FINANCE, ADMIN_FOUNDER.id, org)
    assert ADMIN_FOUNDER.id not in decision.eligible


@pytest.mark.parametrize(
    ("case", "reset", "at", "expected"),
    [
        ("rien de confirmé", _reset(EMPLOYEE), AT, policy.Status.WAITING),
        ("employé, confirmé par le Président", _reset(EMPLOYEE, PRES), AT, policy.Status.READY),
        ("fondateur, un seul fondateur sur deux", _reset(FINANCE, FOUNDER_A), AT,
         policy.Status.WAITING),
        ("fondateur, deux fondateurs", _reset(FINANCE, FOUNDER_A, FOUNDER_B), AT,
         policy.Status.READY),
        ("le Président ne compte pas pour un rôle sensible", _reset(FINANCE, PRES, FOUNDER_A), AT,
         policy.Status.WAITING),
        ("exécutée", _reset(EMPLOYEE, PRES, executed=True), AT, policy.Status.EXECUTED),
        ("échue après 24 heures", _reset(EMPLOYEE, PRES), AT + timedelta(hours=24),
         policy.Status.EXPIRED),
        ("encore valable juste avant", _reset(EMPLOYEE, PRES),
         AT + timedelta(hours=23, minutes=59), policy.Status.READY),
    ],
)  # fmt: skip
def test_status(case: str, reset: policy.Reset, at: datetime, expected: policy.Status) -> None:
    assert policy.status(reset, ORG, at) is expected, case


@pytest.mark.parametrize(
    ("case", "confirmer", "reset", "allowed"),
    [
        ("le Président, pour un employé", PRES, _reset(EMPLOYEE), True),
        ("un fondateur, pour la finance", FOUNDER_A, _reset(FINANCE), True),
        ("le second fondateur", FOUNDER_B, _reset(FINANCE, FOUNDER_A), True),
        ("le même fondateur deux fois", FOUNDER_A, _reset(FINANCE, FOUNDER_A), False),
        ("le Président, pour la finance", PRES, _reset(FINANCE), False),
        ("la personne elle-même", FOUNDER_A, _reset(FOUNDER_A), False),
        ("l'administrateur qui ouvre", ADMIN, _reset(EMPLOYEE), False),
        ("un autre administrateur", ADMIN_2, _reset(EMPLOYEE), False),
        ("les RH", HR, _reset(EMPLOYEE), False),
        ("déjà prête", FOUNDER_B, _reset(EMPLOYEE, PRES), False),
        ("déjà exécutée", PRES, _reset(EMPLOYEE, executed=True), False),
    ],
)
def test_who_confirms(
    case: str, confirmer: policy.Member, reset: policy.Reset, allowed: bool
) -> None:
    assert policy.may_confirm(confirmer.id, reset, ORG, AT).allowed is allowed, case


def test_no_confirmation_after_expiry() -> None:
    late = AT + policy.VALIDITY
    assert not policy.may_confirm(PRES.id, _reset(EMPLOYEE), ORG, late).allowed


@pytest.mark.parametrize(
    ("case", "executor", "reset", "allowed"),
    [
        ("l'administrateur, identité confirmée", ADMIN, _reset(EMPLOYEE, PRES), True),
        ("un autre administrateur, identité confirmée", ADMIN_2, _reset(EMPLOYEE, PRES), True),
        ("avant la confirmation", ADMIN, _reset(EMPLOYEE), False),
        ("un seul fondateur sur deux", ADMIN, _reset(FINANCE, FOUNDER_A), False),
        ("le Président n'exécute pas", PRES, _reset(EMPLOYEE, PRES), False),
        ("pour soi-même", ADMIN_2, _reset(ADMIN_2, FOUNDER_A, FOUNDER_B), False),
        ("déjà exécutée", ADMIN, _reset(EMPLOYEE, PRES, executed=True), False),
    ],
)
def test_who_executes(
    case: str, executor: policy.Member, reset: policy.Reset, allowed: bool
) -> None:
    assert policy.may_execute(executor, reset, ORG, AT).allowed is allowed, case


def test_the_executor_never_confirmed() -> None:
    """Un fondateur administrateur ne compte pas comme confirmation ; il n'exécute pas non plus
    une demande où il figure parmi ceux qui ont confirmé."""
    reset = _reset(FINANCE, FOUNDER_A, FOUNDER_B, ADMIN_FOUNDER)
    org = (*ORG, ADMIN_FOUNDER)
    assert policy.status(reset, org, AT) is policy.Status.READY
    assert not policy.may_execute(ADMIN_FOUNDER, reset, org, AT).allowed


def test_no_execution_after_expiry() -> None:
    late = AT + policy.VALIDITY
    assert not policy.may_execute(ADMIN, _reset(EMPLOYEE, PRES), ORG, late).allowed
