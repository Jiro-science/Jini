"""Initialisation : confirmation et contestation (ADR-0022), tableaux de cas.

Les droits de l'initialisation attendent la confirmation d'un Président et d'un fondateur,
deux personnes différentes du fichier ; l'administrateur technique est exclu ; une
contestation bloque tout. Changer une règle = modifier ce tableau (D24).
"""

import uuid

import pytest

from jini.identity.roles import Capacity, Function
from jini.policies.bootstrap import (
    Review,
    ReviewOutcome,
    RunMember,
    RunStatus,
    can_be_confirmed,
    may_review,
    run_status,
)

F, P, T = Capacity.FOUNDER, Function.PRESIDENT, Function.TECH_ADMIN


def member(n: int, *roles: Function | Capacity) -> RunMember:
    return RunMember(
        uuid.UUID(int=n),
        frozenset(r for r in roles if isinstance(r, Function)),
        frozenset(r for r in roles if isinstance(r, Capacity)),
    )


PRESIDENT = member(1, P)
PRESIDENT_FOUNDER = member(2, P, F)
FOUNDER = member(3, F)
FOUNDER_2 = member(4, F)
ADMIN_FOUNDER = member(5, T, F)
ADMIN_PRESIDENT = member(6, T, P)
FINANCE = member(7, Function.FINANCE)
OUTSIDER = member(8)


def ok(m: RunMember) -> Review:
    return Review(m.user_id, ReviewOutcome.CONFIRMED)


def no(m: RunMember) -> Review:
    return Review(m.user_id, ReviewOutcome.CONTESTED)


@pytest.mark.parametrize(
    ("members", "confirmable"),
    [
        ([PRESIDENT, FOUNDER, FINANCE], True),
        ([PRESIDENT_FOUNDER, FOUNDER, FINANCE], True),
        # Le Président fondateur ne peut pas être aussi « le fondateur » qui confirme.
        ([PRESIDENT_FOUNDER, FINANCE], False),
        ([FOUNDER, FOUNDER_2, FINANCE], False),
        ([PRESIDENT, FINANCE], False),
        # L'administrateur technique ne compte ni comme fondateur ni comme Président.
        ([PRESIDENT, ADMIN_FOUNDER], False),
        ([ADMIN_PRESIDENT, FOUNDER], False),
    ],
)
def test_file_must_remain_confirmable(members: list[RunMember], confirmable: bool) -> None:
    assert can_be_confirmed(members).allowed is confirmable


MEMBERS = [PRESIDENT_FOUNDER, FOUNDER, FOUNDER_2, ADMIN_FOUNDER, FINANCE]


@pytest.mark.parametrize(
    ("reviews", "status"),
    [
        ([], RunStatus.PENDING),
        ([ok(PRESIDENT_FOUNDER)], RunStatus.PENDING),
        ([ok(FOUNDER)], RunStatus.PENDING),
        ([ok(FOUNDER), ok(FOUNDER_2)], RunStatus.PENDING),
        ([ok(PRESIDENT_FOUNDER), ok(FOUNDER)], RunStatus.CONFIRMED),
        ([ok(FOUNDER_2), ok(PRESIDENT_FOUNDER)], RunStatus.CONFIRMED),
        # Une réponse d'une personne non éligible est sans effet.
        ([ok(PRESIDENT_FOUNDER), ok(ADMIN_FOUNDER)], RunStatus.PENDING),
        ([ok(PRESIDENT_FOUNDER), ok(FINANCE)], RunStatus.PENDING),
        ([no(ADMIN_FOUNDER)], RunStatus.PENDING),
        ([no(OUTSIDER)], RunStatus.PENDING),
        # Une contestation bloque, même après les confirmations.
        ([no(FOUNDER_2)], RunStatus.CONTESTED),
        ([ok(PRESIDENT_FOUNDER), ok(FOUNDER), no(FOUNDER_2)], RunStatus.CONTESTED),
        ([no(PRESIDENT_FOUNDER), ok(FOUNDER)], RunStatus.CONTESTED),
    ],
)
def test_run_status(reviews: list[Review], status: RunStatus) -> None:
    assert run_status(MEMBERS, reviews) is status


@pytest.mark.parametrize(
    ("reviewer", "reviews", "allowed"),
    [
        (PRESIDENT_FOUNDER, [], True),
        (FOUNDER, [ok(PRESIDENT_FOUNDER)], True),
        (FOUNDER_2, [ok(FOUNDER)], True),
        (ADMIN_FOUNDER, [], False),
        (FINANCE, [], False),
        (OUTSIDER, [], False),
        # Une seule réponse par personne.
        (FOUNDER, [ok(FOUNDER)], False),
        # Plus rien à dire une fois confirmée ou contestée.
        (FOUNDER_2, [ok(PRESIDENT_FOUNDER), ok(FOUNDER)], False),
        (FOUNDER, [no(FOUNDER_2)], False),
    ],
)
def test_may_review(reviewer: RunMember, reviews: list[Review], allowed: bool) -> None:
    assert may_review(reviewer.user_id, MEMBERS, reviews).allowed is allowed
