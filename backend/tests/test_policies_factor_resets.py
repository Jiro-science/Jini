"""Déblocage d'une personne (ADR-0052, porteur 22/12/2026) : tableau de cas de qui débloque."""

import uuid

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
FOUNDER = _member(Capacity.FOUNDER)
FOUNDER_2 = _member(Capacity.FOUNDER)
ADMIN = _member(Function.TECH_ADMIN)
EMPLOYEE = _member(Function.EMPLOYEE)
FINANCE = _member(Function.FINANCE)
GM = _member(Function.GENERAL_MANAGER)
HR = _member(Function.HR)
ASSOCIATE = _member(Capacity.EXTERNAL_SHAREHOLDER)


@pytest.mark.parametrize(
    ("case", "actor", "person", "allowed"),
    [
        ("le Président débloque un employé", PRES, EMPLOYEE, True),
        ("le Président débloque la finance", PRES, FINANCE, True),
        ("le Président débloque un fondateur", PRES, FOUNDER, True),
        ("un fondateur débloque le Président", FOUNDER, PRES, True),
        ("un fondateur débloque un autre fondateur", FOUNDER, FOUNDER_2, True),
        ("un fondateur débloque un employé", FOUNDER, EMPLOYEE, True),
        ("le Président ne se débloque pas lui-même", PRES, PRES, False),
        ("un fondateur ne se débloque pas lui-même", FOUNDER, FOUNDER, False),
        ("l'administrateur technique ne débloque pas", ADMIN, EMPLOYEE, False),
        ("la finance ne débloque pas", FINANCE, EMPLOYEE, False),
        ("le directeur général ne débloque pas", GM, EMPLOYEE, False),
        ("les RH ne débloquent pas", HR, EMPLOYEE, False),
        ("un employé ne débloque pas", EMPLOYEE, HR, False),
        ("un associé extérieur ne débloque pas", ASSOCIATE, EMPLOYEE, False),
    ],
)
def test_who_unlocks(case: str, actor: policy.Member, person: policy.Member, allowed: bool) -> None:
    decision = policy.may_reset(actor, person)
    assert decision.allowed is allowed, case
    assert allowed or decision.reason, case


@pytest.mark.parametrize(
    ("member", "sensitive"),
    [(PRES, True), (FOUNDER, True), (FINANCE, True), (ADMIN, True), (EMPLOYEE, False), (HR, False)],
)
def test_sensitive_roles_are_anchored(member: policy.Member, sensitive: bool) -> None:
    assert member.sensitive is sensitive
