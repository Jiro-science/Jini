"""Circuits réglables (porteur, 18/11/2026) : tableaux de cas de policies.circuits, et circuits
de la SPEC reproduits à l'identique par défaut."""

import uuid
from decimal import Decimal

import pytest

from jini.policies import capital, circuits, expenses
from jini.policies.circuits import Rules, make_step, progress, validate

HEAD, FIN, FIN2, PRES, GM, EMP, F1 = (uuid.uuid4() for _ in range(7))
HOLDERS = {
    "department_head": frozenset({HEAD}),
    "finance": frozenset({FIN, FIN2}),
    "president": frozenset({PRES}),
    "general_manager": frozenset({GM}),
    "founder": frozenset({F1}),
}


def test_two_people_at_the_same_step() -> None:
    """« Combien de personnes » : deux membres de la finance, différents de l'auteur."""
    rules = Rules((make_step(("finance",), count=2),))
    first = progress(rules, HOLDERS, frozenset({EMP}), (), False)
    assert not first.done and first.waiting == {FIN, FIN2}
    second = progress(rules, HOLDERS, frozenset({EMP}), (FIN,), False)
    assert not second.done and second.waiting == {FIN2}  # jamais deux fois la même personne
    assert progress(rules, HOLDERS, frozenset({EMP}), (FIN, FIN2), False).done


def test_not_enough_people_blocks() -> None:
    rules = Rules((make_step(("finance",), count=3),))
    state = progress(rules, HOLDERS, frozenset({EMP}), (FIN, FIN2), False)
    assert not state.done and state.waiting == frozenset()  # blocage, jamais d'effet seul


def test_the_author_never_validates() -> None:
    rules = Rules((make_step(("finance",)),))
    assert progress(rules, HOLDERS, frozenset({FIN}), (), False).waiting == {FIN2}


def test_a_step_above_the_threshold_only() -> None:
    rules = Rules(
        (make_step(("department_head",)), make_step(("general_manager",), above_threshold=True))
    )
    assert progress(rules, HOLDERS, frozenset({EMP}), (HEAD,), False).done
    above = progress(rules, HOLDERS, frozenset({EMP}), (HEAD,), True)
    assert not above.done and above.waiting == {GM}


@pytest.mark.parametrize(
    ("case", "rules", "problem"),
    [
        ("aucune étape", Rules(()), True),
        ("rôle inconnu", Rules((make_step(("ami",)),)), True),
        ("quatre personnes", Rules((make_step(("finance",), count=4),)), True),
        ("doublon", Rules((make_step(("finance", "finance")),)), True),
        (
            "première étape au-dessus du seuil",
            Rules((make_step(("finance",), above_threshold=True),)),
            True,
        ),
        ("circuit valable", Rules((make_step(("president", "founder"), count=2),)), False),
    ],
)
def test_validation_of_a_setting(case: str, rules: Rules, problem: bool) -> None:
    assert (validate(rules) is not None) is problem, case


def test_a_saved_setting_round_trips_with_the_spec_semantics() -> None:
    for default in (expenses.DEFAULT_RULES, capital.DEFAULT_RULES):
        assert circuits.loads(circuits.dumps(default), default) == default
    assert circuits.loads("pas du json", expenses.DEFAULT_RULES) is None
    assert circuits.loads('{"steps": []}', expenses.DEFAULT_RULES) is None


def test_expenses_follow_a_custom_circuit() -> None:
    """Exemple : toute dépense validée par deux personnes de la finance."""
    rules = Rules((make_step(("finance",), count=2),))
    circuit = expenses.Circuit(
        frozenset({HEAD}), frozenset({FIN, FIN2}), frozenset({PRES}), rules=rules
    )
    small = expenses.Expense(EMP, Decimal(1000))
    assert expenses.expected(small, circuit, Decimal(10**6)) == {FIN, FIN2}
    once = expenses.Expense(EMP, Decimal(1000), (FIN,))
    assert (
        expenses.status(once, circuit, Decimal(10**6)) is expenses.ExpenseStatus.PARTIALLY_APPROVED
    )
    twice = expenses.Expense(EMP, Decimal(1000), (FIN, FIN2))
    assert expenses.status(twice, circuit, Decimal(10**6)) is expenses.ExpenseStatus.APPROVED


def test_capital_needs_every_required_validation() -> None:
    """Exemple : un mouvement validé par le Président puis par un fondateur."""
    rules = Rules((make_step(("president",)), make_step(("founder",))), skip_conflicted_pool=False)
    holders = capital.Holders(frozenset({PRES}), frozenset({FIN}), frozenset({F1}), rules=rules)
    movement = capital.Movement(FIN, frozenset())
    assert capital.eligible_validators(movement, holders) == {PRES}
    assert not capital.completes(movement, holders, PRES)  # le Président vise
    from datetime import UTC, datetime

    endorsed = capital.Movement(
        FIN,
        frozenset(),
        (capital.MovementEvent(capital.EventKind.ENDORSED, PRES, datetime.now(UTC)),),
    )
    assert capital.eligible_validators(endorsed, holders) == {F1}
    assert capital.completes(endorsed, holders, F1)  # le fondateur valide : délai ouvert
