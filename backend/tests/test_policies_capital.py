"""Circuit des mouvements de capital (SPEC §5.2) : tableaux de cas (D24)."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from jini.policies.capital import (
    EventKind,
    Holders,
    Movement,
    MovementEvent,
    MovementStatus,
    becomes_effective,
    may_amount,
    may_date,
    may_oppose,
    may_propose,
    may_resolve,
    may_validate,
    status,
)

PRES, FIN, FIN2, FOUND, ASSOC, OTHER = (uuid.uuid4() for _ in range(6))
T0 = datetime(2026, 11, 17, 9, tzinfo=UTC)
WEEK = timedelta(days=7)
FULL = Holders(
    presidents=frozenset({PRES}),
    finance=frozenset({FIN, FIN2}),
    founders=frozenset({FOUND, PRES}),
)
ONE_FIN = Holders(frozenset({PRES}), frozenset({FIN}), frozenset({FOUND}))
NO_FIN = Holders(frozenset({PRES}), frozenset(), frozenset({FOUND}))
NOBODY = Holders(frozenset(), frozenset(), frozenset({FOUND}))


@pytest.mark.parametrize(
    ("actor", "parties", "holders", "allowed"),
    [
        (FIN, {ASSOC}, FULL, True),
        (FIN2, {ASSOC}, FULL, True),
        (PRES, {ASSOC}, FULL, False),  # la finance existe : elle propose
        (ASSOC, {ASSOC}, FULL, False),
        (FIN, {FIN}, ONE_FIN, False),  # la finance est partie : recours au Président
        (PRES, {FIN}, ONE_FIN, True),
        (PRES, {ASSOC}, NO_FIN, True),  # finance vacante (D30)
        (PRES, {PRES}, NO_FIN, False),  # Président partie, finance vacante : blocage
        (OTHER, {ASSOC}, NOBODY, False),
    ],
)
def test_may_propose(
    actor: uuid.UUID, parties: set[uuid.UUID], holders: Holders, allowed: bool
) -> None:
    assert may_propose(actor, parties, holders).allowed is allowed


def _movement(proposer: uuid.UUID, parties: set[uuid.UUID], *events: MovementEvent) -> Movement:
    return Movement(proposer, frozenset(parties), tuple(events))


@pytest.mark.parametrize(
    ("actor", "movement", "holders", "allowed"),
    [
        (PRES, _movement(FIN, {ASSOC}), FULL, True),
        (FIN2, _movement(FIN, {ASSOC}), FULL, False),  # le Président est éligible : lui seul
        (FIN, _movement(FIN, {ASSOC}), FULL, False),  # jamais sa propre opération
        # Le Président est partie : l'autre membre de la finance valide.
        (FIN2, _movement(FIN, {PRES}), FULL, True),
        (PRES, _movement(FIN, {PRES}), FULL, False),
        # Président partie, une seule personne à la finance, qui a proposé : blocage.
        (FIN, _movement(FIN, {PRES}), ONE_FIN, False),
        # Finance vacante : le Président a proposé, personne ne peut valider.
        (PRES, _movement(PRES, {ASSOC}), NO_FIN, False),
        # Déjà validé : plus de validation.
        (PRES, _movement(FIN, {ASSOC}, MovementEvent(EventKind.VALIDATED, PRES, T0)), FULL, False),
    ],
)
def test_may_validate(
    actor: uuid.UUID, movement: Movement, holders: Holders, allowed: bool
) -> None:
    assert may_validate(actor, movement, holders, T0, WEEK).allowed is allowed


def test_blocked_without_eligible_validator_gives_a_reason() -> None:
    decision = may_validate(FIN, _movement(FIN, {PRES}), ONE_FIN, T0, WEEK)
    assert not decision.allowed and "Aucun valideur" in (decision.reason or "")


VALIDATED = _movement(FIN, {ASSOC}, MovementEvent(EventKind.VALIDATED, PRES, T0))


@pytest.mark.parametrize(
    ("actor", "movement", "now", "allowed"),
    [
        (FOUND, VALIDATED, T0 + timedelta(days=1), True),
        (PRES, VALIDATED, T0 + timedelta(days=1), True),  # le Président fondateur aussi
        (FIN, VALIDATED, T0 + timedelta(days=1), False),  # pas fondateur
        (FOUND, VALIDATED, T0 + WEEK, False),  # délai écoulé
        (FOUND, _movement(FIN, {ASSOC}), T0, False),  # pas encore validé
        (
            FOUND,
            _movement(
                FIN,
                {ASSOC},
                MovementEvent(EventKind.VALIDATED, PRES, T0),
                MovementEvent(EventKind.OPPOSED, FOUND, T0),
            ),
            T0 + timedelta(days=1),
            False,
        ),  # déjà suspendu
    ],
)
def test_may_oppose(actor: uuid.UUID, movement: Movement, now: datetime, allowed: bool) -> None:
    assert may_oppose(actor, movement, FULL, now, WEEK).allowed is allowed


@pytest.mark.parametrize(
    ("events", "expected"),
    [
        ((), MovementStatus.PROPOSED),
        ((MovementEvent(EventKind.REJECTED, PRES, T0),), MovementStatus.REJECTED),
        ((MovementEvent(EventKind.VALIDATED, PRES, T0),), MovementStatus.VALIDATED),
        (
            (
                MovementEvent(EventKind.VALIDATED, PRES, T0),
                MovementEvent(EventKind.OPPOSED, FOUND, T0),
            ),
            MovementStatus.SUSPENDED,
        ),
        (
            (
                MovementEvent(EventKind.VALIDATED, PRES, T0),
                MovementEvent(EventKind.EFFECTIVE, None, T0 + WEEK),
            ),
            MovementStatus.EFFECTIVE,
        ),
    ],
)
def test_status(events: tuple[MovementEvent, ...], expected: MovementStatus) -> None:
    assert status(_movement(FIN, {ASSOC}, *events), T0, WEEK) is expected


@pytest.mark.parametrize(
    ("movement", "now", "expected"),
    [
        (VALIDATED, T0 + WEEK - timedelta(seconds=1), False),
        (VALIDATED, T0 + WEEK, True),
        (_movement(FIN, {ASSOC}), T0 + 2 * WEEK, False),  # jamais validé : jamais effectif
        (
            _movement(
                FIN,
                {ASSOC},
                MovementEvent(EventKind.VALIDATED, PRES, T0),
                MovementEvent(EventKind.OPPOSED, FOUND, T0 + timedelta(days=1)),
            ),
            T0 + 2 * WEEK,
            False,
        ),  # suspendu : jamais effectif sans décision
    ],
)
def test_becomes_effective(movement: Movement, now: datetime, expected: bool) -> None:
    assert becomes_effective(movement, now, WEEK) is expected


OPPOSED = (
    MovementEvent(EventKind.VALIDATED, PRES, T0),
    MovementEvent(EventKind.OPPOSED, FOUND, T0 + timedelta(days=1)),
)


@pytest.mark.parametrize(
    ("events", "expected", "effective_after_delay"),
    [
        (OPPOSED, MovementStatus.SUSPENDED, False),
        (
            (*OPPOSED, MovementEvent(EventKind.LIFTED, PRES, T0 + timedelta(days=2))),
            MovementStatus.VALIDATED,
            True,
        ),
        (
            (*OPPOSED, MovementEvent(EventKind.CANCELLED, PRES, T0 + timedelta(days=2))),
            MovementStatus.CANCELLED,
            False,
        ),
        (
            (
                *OPPOSED,
                MovementEvent(EventKind.LIFTED, PRES, T0 + timedelta(days=2)),
                MovementEvent(EventKind.OPPOSED, FOUND, T0 + timedelta(days=3)),
            ),
            MovementStatus.SUSPENDED,
            False,
        ),  # nouvelle opposition après la levée
    ],
)
def test_decision_lifts_or_cancels_a_suspension(
    events: tuple[MovementEvent, ...], expected: MovementStatus, effective_after_delay: bool
) -> None:
    movement = _movement(FIN, {ASSOC}, *events)
    assert status(movement, T0, WEEK) is expected
    assert becomes_effective(movement, T0 + 2 * WEEK, WEEK) is effective_after_delay


def test_only_a_suspended_movement_is_resolved() -> None:
    assert may_resolve(_movement(FIN, {ASSOC}, *OPPOSED), T0, WEEK).allowed
    assert not may_resolve(VALIDATED, T0, WEEK).allowed


@pytest.mark.parametrize(
    ("day", "allowed"),
    [(date(2026, 12, 22), True), (date(2026, 12, 23), True), (date(2026, 12, 24), False)],
)
def test_a_movement_is_never_dated_in_the_future(day: date, allowed: bool) -> None:
    assert may_date(day, date(2026, 12, 23)).allowed is allowed


@pytest.mark.parametrize(
    ("kind", "shares", "price", "amount", "allowed"),
    [
        ("subscription", 10, "10000", "100000", True),
        ("subscription", 10, "10000", "100000.00", True),
        ("subscription", 10, "10000", "5", False),
        ("subscription", 10, "10000", "100001", False),
        ("subscription", 3, "333.33", "999.99", True),
        ("subscription", 3, "333.33", "1000", False),  # jamais d'arrondi
        ("share_transfer", 10, "0", "0", True),
        ("share_transfer", 10, "0", "1", False),
        ("share_transfer", 10, None, "0", True),  # cession gratuite
        ("share_transfer", 10, None, "12345", True),  # prix inconnu
        ("in_kind_contribution", 10, "10000", "90000", False),
        ("cash_contribution", 10, "10000", "100000", True),
        ("correction", -10, "10000", "100000", True),
        ("correction", -10, "10000", "1", False),
        ("capital_payment", 0, "10000", "40000", True),  # versement partiel
    ],
)
def test_a_filled_price_fixes_the_amount(
    kind: str, shares: int, price: str | None, amount: str, allowed: bool
) -> None:
    unit_price = None if price is None else Decimal(price)
    assert may_amount(kind, shares, unit_price, Decimal(amount)).allowed is allowed
