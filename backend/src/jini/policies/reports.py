"""Signalements sur le capital (SPEC §4.4, §5.6, D39).

- Qui signale : l'actionnaire sur ses propres lignes, les fondateurs sur toutes ; pourquoi
  obligatoire.
- Qui traite : un fondateur non concerné (ni auteur, ni valideur, ni partie de la ligne),
  désigné à tour de rôle : celui qui a le moins de signalements en cours, puis l'ordre stable des
  identifiants. Personne d'éligible : à porter au registre des décisions (aucun traitement auto).
- Statuts : open → under_review → resolved ou rejected (motif obligatoire pour clore).

Interface pure ; tests/test_policies_reports.py en est la spécification (D24).
"""

import uuid
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from enum import StrEnum

from jini.policies.common import PolicyDecision, allow, block


class ReportStatus(StrEnum):
    OPEN = "open"
    UNDER_REVIEW = "under_review"
    RESOLVED = "resolved"
    REJECTED = "rejected"


TRANSITIONS: dict[ReportStatus, frozenset[ReportStatus]] = {
    ReportStatus.OPEN: frozenset(
        {ReportStatus.UNDER_REVIEW, ReportStatus.RESOLVED, ReportStatus.REJECTED}
    ),
    ReportStatus.UNDER_REVIEW: frozenset({ReportStatus.RESOLVED, ReportStatus.REJECTED}),
    ReportStatus.RESOLVED: frozenset(),
    ReportStatus.REJECTED: frozenset(),
}


def may_report(
    actor: uuid.UUID, line_owners: Iterable[uuid.UUID], founders: Iterable[uuid.UUID]
) -> PolicyDecision:
    if actor in set(line_owners) or actor in set(founders):
        return allow({actor})
    return block("Seul l'actionnaire concerné ou un fondateur peut signaler cette ligne")


def choose_handler(
    founders: Iterable[uuid.UUID],
    concerned: Iterable[uuid.UUID],
    open_counts: Mapping[uuid.UUID, int],
) -> uuid.UUID | None:
    """Fondateur non concerné le moins chargé ; None : personne d'éligible, à porter au
    registre des décisions."""
    eligible = sorted(set(founders) - set(concerned), key=str)
    if not eligible:
        return None
    return min(eligible, key=lambda person: (open_counts.get(person, 0), str(person)))


def may_change(
    actor: uuid.UUID, handler: uuid.UUID | None, current: ReportStatus, target: ReportStatus
) -> PolicyDecision:
    if handler is None or actor != handler:
        return block("Seul le fondateur désigné traite ce signalement")
    if target not in TRANSITIONS[current]:
        return block("Changement de statut impossible")
    return allow({actor})


def may_report_now(
    effective_at: datetime | None, now: datetime, window: timedelta
) -> PolicyDecision:
    """Délai de signalement sur un investissement (ADR-0032) : tant que la ligne n'est pas
    effective, et pendant `window` après son effet ; ensuite, correction par le circuit 5.2."""
    if effective_at is None or now <= effective_at + window:
        return allow(frozenset())
    return block("Délai de signalement écoulé : demandez une correction par le circuit du capital")


def followup_stage(
    created_at: datetime,
    answered: bool,
    now: datetime,
    reminder: timedelta,
    escalation: timedelta,
) -> str | None:
    """Étape due pour un signalement sans réponse (ADR-0032) : rappel, puis remontée au registre
    des décisions ; None si une réponse existe ou si rien n'est encore dû."""
    if answered:
        return None
    if now >= created_at + escalation:
        return "escalation"
    if now >= created_at + reminder:
        return "reminder"
    return None
