"""Statut d'une exécution de l'initialisation, calculé depuis la base (ADR-0022).

Le statut n'est jamais stocké : il découle des fonctions et qualités créées par l'exécution
et des réponses enregistrées, appliquées à la règle de `jini.policies.bootstrap`.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.bootstrap.models import BootstrapReview, BootstrapRun
from jini.identity.models import CapacityAssignment, FunctionAssignment
from jini.identity.roles import Capacity, Function
from jini.policies.bootstrap import (
    Review,
    ReviewOutcome,
    RunMember,
    RunStatus,
    may_review,
    run_status,
)


def run_members(db: Session, run_id: uuid.UUID) -> list[RunMember]:
    functions: dict[uuid.UUID, set[Function]] = defaultdict(set)
    capacities: dict[uuid.UUID, set[Capacity]] = defaultdict(set)
    for user_id, function in db.execute(
        select(FunctionAssignment.user_id, FunctionAssignment.function).where(
            FunctionAssignment.bootstrap_run_id == run_id
        )
    ):
        functions[user_id].add(Function(function))
    for user_id, capacity in db.execute(
        select(CapacityAssignment.user_id, CapacityAssignment.capacity).where(
            CapacityAssignment.bootstrap_run_id == run_id
        )
    ):
        capacities[user_id].add(Capacity(capacity))
    return [
        RunMember(user_id, frozenset(functions[user_id]), frozenset(capacities[user_id]))
        for user_id in functions.keys() | capacities.keys()
    ]


def run_reviews(db: Session, run_id: uuid.UUID) -> list[Review]:
    return [
        Review(user_id, ReviewOutcome(outcome))
        for user_id, outcome in db.execute(
            select(BootstrapReview.user_id, BootstrapReview.outcome).where(
                BootstrapReview.run_id == run_id
            )
        )
    ]


def status_of(db: Session, run_id: uuid.UUID) -> RunStatus:
    return run_status(run_members(db, run_id), run_reviews(db, run_id))


def confirmed_runs(db: Session, run_ids: Iterable[uuid.UUID]) -> frozenset[uuid.UUID]:
    """Exécutions confirmées parmi `run_ids` : les seules dont les droits s'ouvrent."""
    return frozenset(r for r in set(run_ids) if status_of(db, r) is RunStatus.CONFIRMED)


def blocking_run(db: Session) -> uuid.UUID | None:
    """Exécution en attente ou confirmée : tant qu'elle existe, aucune autre n'est permise
    (RG-35, ADR-0022). Une exécution contestée ne bloque pas."""
    for run_id in db.scalars(select(BootstrapRun.id).order_by(BootstrapRun.executed_at)):
        if status_of(db, run_id) is not RunStatus.CONTESTED:
            return run_id
    return None


def review_pending_for(db: Session, user_id: uuid.UUID) -> bool:
    """Une initialisation attend la réponse de cette personne (« Mon compte »)."""
    run_id = blocking_run(db)
    if run_id is None:
        return False
    return may_review(user_id, run_members(db, run_id), run_reviews(db, run_id)).allowed
