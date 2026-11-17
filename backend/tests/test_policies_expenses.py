"""Circuit des dépenses (SPEC §5.3) : tableaux de cas (D24)."""

import uuid
from decimal import Decimal

import pytest

from jini.policies.expenses import (
    Circuit,
    Expense,
    ExpenseStatus,
    first_validators,
    may_decide,
    second_validators,
    status,
)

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
