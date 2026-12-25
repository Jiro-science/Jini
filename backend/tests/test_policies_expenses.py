"""Circuit des dépenses (SPEC §5.3) : tableaux de cas (D24)."""

import uuid
from decimal import Decimal

import pytest

from jini.policies.expenses import (
    Circuit,
    Expense,
    ExpenseStatus,
    PaymentStatus,
    first_validators,
    may_decide,
    may_decide_together,
    may_settle,
    may_withdraw,
    payment_status,
    second_validators,
    status,
)
from jini.policies.expenses import expected as expected_validators

HEAD, FIN, FIN2, PRES, EMP = (uuid.uuid4() for _ in range(5))
FULL = Circuit(frozenset({HEAD}), frozenset({FIN, FIN2}), frozenset({PRES}))
NO_HEAD = Circuit(frozenset(), frozenset({FIN}), frozenset({PRES}))
ONE_FIN = Circuit(frozenset({HEAD}), frozenset({FIN}), frozenset({PRES}))
T = Decimal(100_000)
SMALL, BIG = Decimal(50_000), Decimal(500_000)


@pytest.mark.parametrize(
    ("author", "circuit", "expected"),
    [
        (EMP, FULL, {HEAD}),  # cas normal : responsable du pôle
        (HEAD, FULL, {FIN, FIN2}),  # l'auteur est le responsable : la finance
        (EMP, NO_HEAD, {FIN}),  # pôle sans responsable : la finance
        (FIN, NO_HEAD, set()),  # seul membre de la finance, auteur : personne → blocage
    ],
)
def test_first_validators(author: uuid.UUID, circuit: Circuit, expected: set[uuid.UUID]) -> None:
    assert first_validators(Expense(author, SMALL), circuit) == frozenset(expected)


@pytest.mark.parametrize(
    ("expense", "circuit", "expected"),
    [
        (Expense(EMP, BIG, (HEAD,)), FULL, {PRES}),  # cas normal : le Président
        (
            Expense(PRES, BIG, (FIN,)),
            FULL,
            {FIN2},
        ),  # Président auteur : la finance, pas l'auteur du premier visa
        (Expense(EMP, BIG, (PRES,)), FULL, {FIN, FIN2}),  # Président a déjà validé : la finance
        (Expense(PRES, BIG, (FIN,)), ONE_FIN, set()),  # personne d'autre : blocage
    ],
)
def test_second_validators(expense: Expense, circuit: Circuit, expected: set[uuid.UUID]) -> None:
    assert second_validators(expense, circuit) == frozenset(expected)


@pytest.mark.parametrize(
    ("expense", "threshold", "expected"),
    [
        (Expense(EMP, SMALL), T, ExpenseStatus.SUBMITTED),
        (Expense(EMP, SMALL, (HEAD,)), T, ExpenseStatus.APPROVED),  # sous le seuil : une validation
        (Expense(EMP, BIG, (HEAD,)), T, ExpenseStatus.PARTIALLY_APPROVED),
        (Expense(EMP, BIG, (HEAD, PRES)), T, ExpenseStatus.APPROVED),
        (Expense(EMP, SMALL, (HEAD,)), None, ExpenseStatus.PARTIALLY_APPROVED),  # seuil non fixé
        (Expense(EMP, BIG, (), True), T, ExpenseStatus.REJECTED),
        (Expense(FIN, SMALL), T, ExpenseStatus.SUBMITTED),
    ],
)
def test_status(expense: Expense, threshold: Decimal | None, expected: ExpenseStatus) -> None:
    assert status(expense, FULL, threshold) is expected


@pytest.mark.parametrize(
    ("actor", "expense", "threshold", "allowed"),
    [
        (HEAD, Expense(EMP, SMALL), T, True),
        (HEAD, Expense(EMP, T), T, True),  # au seuil : une seule validation
        (HEAD, Expense(EMP, BIG), T, False),  # au-dessus : une par une
        (PRES, Expense(EMP, BIG, (HEAD,)), T, False),
        (HEAD, Expense(EMP, SMALL), None, False),  # seuil non fixé
        (HEAD, Expense(HEAD, SMALL), T, False),  # jamais la sienne
        (PRES, Expense(EMP, SMALL), T, False),
        (HEAD, Expense(EMP, SMALL, (HEAD,)), T, False),
    ],
)
def test_validating_several_at_once(
    actor: uuid.UUID, expense: Expense, threshold: Decimal | None, allowed: bool
) -> None:
    """ADR-0062."""
    assert may_decide_together(actor, expense, FULL, threshold).allowed is allowed


def test_blocked_when_nobody_is_eligible() -> None:
    assert status(Expense(FIN, SMALL), NO_HEAD, T) is ExpenseStatus.BLOCKED
    decision = may_decide(FIN, Expense(FIN, SMALL), NO_HEAD, T)
    assert not decision.allowed and "Aucun valideur" in (decision.reason or "")


@pytest.mark.parametrize(
    ("actor", "expense", "allowed"),
    [
        (HEAD, Expense(EMP, SMALL), True),
        (EMP, Expense(EMP, SMALL), False),  # jamais l'auteur
        (PRES, Expense(EMP, SMALL), False),  # pas le valideur attendu
        (HEAD, Expense(EMP, BIG, (HEAD,)), False),  # deux personnes différentes
        (PRES, Expense(EMP, BIG, (HEAD,)), True),
        (HEAD, Expense(EMP, SMALL, (HEAD,)), False),  # déjà approuvée
    ],
)
def test_may_decide(actor: uuid.UUID, expense: Expense, allowed: bool) -> None:
    assert may_decide(actor, expense, FULL, T).allowed is allowed


@pytest.mark.parametrize(
    ("actor", "expense", "circuit", "allowed"),
    [
        (EMP, Expense(EMP, SMALL), FULL, True),
        (EMP, Expense(EMP, BIG, (HEAD,)), FULL, True),  # à mi-circuit : pas encore validée
        (FIN, Expense(FIN, SMALL), NO_HEAD, True),  # bloquée faute de valideur
        (EMP, Expense(EMP, SMALL, (HEAD,)), FULL, False),  # validée
        (EMP, Expense(EMP, SMALL, (), True), FULL, False),  # refusée
        (EMP, Expense(EMP, SMALL, cancelled=True), FULL, False),  # déjà annulée
        (HEAD, Expense(EMP, SMALL), FULL, False),  # un autre que l'auteur
        (PRES, Expense(EMP, SMALL), FULL, False),
    ],
)
def test_the_author_withdraws_before_the_validation(
    actor: uuid.UUID, expense: Expense, circuit: Circuit, allowed: bool
) -> None:
    assert may_withdraw(actor, expense, circuit, T).allowed is allowed


def test_a_cancelled_expense_waits_for_nothing() -> None:
    cancelled = Expense(EMP, SMALL, cancelled=True)
    assert status(cancelled, FULL, T) is ExpenseStatus.CANCELLED
    assert not may_decide(HEAD, cancelled, FULL, T).allowed
    assert payment_status(cancelled, FULL, T, None) is None


@pytest.mark.parametrize(
    ("expense", "expected", "waiting"),
    [
        # Sous le seuil et dans le budget : le responsable seul.
        (Expense(EMP, SMALL, (HEAD,)), ExpenseStatus.APPROVED, None),
        # Sous le seuil, budget dépassé : le responsable, puis le Président.
        (Expense(EMP, SMALL, over_budget=True), ExpenseStatus.SUBMITTED, {HEAD}),
        (
            Expense(EMP, SMALL, (HEAD,), over_budget=True),
            ExpenseStatus.PARTIALLY_APPROVED,
            {PRES},
        ),
        (Expense(EMP, SMALL, (HEAD, PRES), over_budget=True), ExpenseStatus.APPROVED, None),
        # Le Président en est l'auteur : la finance, comme au-dessus du seuil.
        (
            Expense(PRES, SMALL, (HEAD,), over_budget=True),
            ExpenseStatus.PARTIALLY_APPROVED,
            {FIN, FIN2},
        ),
        # Au-dessus du seuil : inchangé, une seule seconde validation.
        (Expense(EMP, BIG, (HEAD,), over_budget=True), ExpenseStatus.PARTIALLY_APPROVED, {PRES}),
        (Expense(EMP, BIG, (HEAD, PRES), over_budget=True), ExpenseStatus.APPROVED, None),
    ],
)
def test_over_budget_needs_the_president(
    expense: Expense, expected: ExpenseStatus, waiting: set[uuid.UUID] | None
) -> None:
    """RG-61."""
    assert status(expense, FULL, T) is expected
    found = expected_validators(expense, FULL, T)
    assert found == (None if waiting is None else frozenset(waiting))


def test_over_budget_is_never_validated_with_others() -> None:
    assert not may_decide_together(HEAD, Expense(EMP, SMALL, over_budget=True), FULL, T).allowed
    assert may_decide(HEAD, Expense(EMP, SMALL, over_budget=True), FULL, T).allowed


@pytest.mark.parametrize(
    ("excluded", "circuit", "waiting"),
    [
        ({HEAD}, FULL, {FIN, FIN2}),  # le responsable est lié au bénéficiaire : la finance
        ({HEAD, FIN}, ONE_FIN, {PRES}),  # puis le Président
        ({HEAD, FIN, PRES}, ONE_FIN, set()),  # personne : blocage, jamais d'accord automatique
        ({FIN}, FULL, {HEAD}),  # sans effet sur le valideur attendu
        ({EMP}, FULL, {HEAD}),
    ],
)
def test_conflict_of_interest(
    excluded: set[uuid.UUID], circuit: Circuit, waiting: set[uuid.UUID]
) -> None:
    """RG-62."""
    expense = Expense(EMP, SMALL, excluded=frozenset(excluded))
    assert expected_validators(expense, circuit, T) == frozenset(waiting)
    assert (status(expense, circuit, T) is ExpenseStatus.BLOCKED) is not bool(waiting)
    for person in excluded:
        assert not may_decide(person, expense, circuit, T).allowed


def test_second_validation_never_goes_to_someone_in_conflict() -> None:
    expense = Expense(EMP, BIG, (HEAD,), excluded=frozenset({PRES}))
    assert expected_validators(expense, FULL, T) == frozenset({FIN, FIN2})


def test_granted_expense_waits_for_payment_only() -> None:
    """RG-63 : accord hérité de la demande, jamais payé par quelqu'un que cela concerne."""
    granted = Expense(EMP, BIG, granted=True, excluded=frozenset({FIN}))
    assert status(granted, FULL, T) is ExpenseStatus.APPROVED
    assert payment_status(granted, FULL, T, None) is PaymentStatus.TO_PAY
    assert not may_decide(HEAD, granted, FULL, T).allowed
    assert not may_withdraw(EMP, granted, FULL, T).allowed
    assert may_settle(FIN2, granted, FULL, T, None).allowed
    assert not may_settle(FIN, granted, FULL, T, None).allowed
    assert payment_status(granted, ONE_FIN, T, None) is PaymentStatus.BLOCKED
