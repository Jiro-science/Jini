"""Engagements récurrents (SPEC §6.D, RG-15) : échéances, montant, statut, renouvellement.

- Périodicité mensuelle, trimestrielle ou annuelle à partir de la première échéance ; une
  échéance au 31 tombe au dernier jour des mois plus courts.
- Montants datés : une occurrence prend le montant en vigueur à sa date (RG-15) ; aucun montant
  en vigueur → pas de dépense générée (jamais de montant deviné).
- Deux montants à la même date de début : le dernier enregistré gagne (porteur, 23/12/2026, #213).
  Une dépense déjà créée avec un autre montant est signalée, jamais modifiée.
- Statut : `active`, `suspended`, `stopped` d'après les événements, dans l'ordre ; un arrêt est
  définitif.
- Avant la date limite de résiliation, le référent reçoit « Toujours utile ? » (délai de rappel) ;
  oui → renouvelé ; non → arrêté.
Interface pure ; tests/test_policies_commitments.py en est la spécification.
"""

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum


class Periodicity(StrEnum):
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


MONTHS = {Periodicity.MONTHLY: 1, Periodicity.QUARTERLY: 3, Periodicity.YEARLY: 12}


class CommitmentStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    STOPPED = "stopped"


def add_months(start: date, months: int) -> date:
    month = start.month - 1 + months
    year = start.year + month // 12
    month = month % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def occurrences(first: date, periodicity: Periodicity, until: date, limit: int = 600) -> list[date]:
    """Échéances de `first` à `until` inclus (au plus `limit`)."""
    found: list[date] = []
    step = MONTHS[periodicity]
    while len(found) < limit:
        due = add_months(first, step * len(found))
        if due > until:
            break
        found.append(due)
    return found


@dataclass(frozen=True)
class DatedAmount:
    valid_from: date
    amount_xaf: Decimal
    recorded_at: datetime


def amount_at(amounts: list[DatedAmount], on: date) -> Decimal | None:
    """Montant en vigueur à une date : le plus récent dont `valid_from` <= date ; à la même date de
    début, le dernier enregistré."""
    current = [a for a in amounts if a.valid_from <= on]
    if not current:
        return None
    return max(current, key=lambda a: (a.valid_from, a.recorded_at)).amount_xaf


def recording_time(now: datetime, last: datetime | None) -> datetime:
    """Heure d'un nouveau montant : toujours après le précédent, sinon « le dernier enregistré »
    ne voudrait rien dire (même instant, horloge recalée)."""
    return now if last is None or now > last else last + timedelta(microseconds=1)


def is_outdated(charged: Decimal, amounts: list[DatedAmount], due: date, closed: bool) -> bool:
    """La dépense d'une échéance ne porte plus le montant en vigueur : à signaler à la finance.
    `closed` : refusée ou annulée, elle est déjà corrigée."""
    expected = amount_at(amounts, due)
    return not closed and expected is not None and charged != expected


def status(events: list[str]) -> CommitmentStatus:
    """Événements dans l'ordre : `suspended`, `resumed`, `stopped`, `renewal_no`."""
    state = CommitmentStatus.ACTIVE
    for kind in events:
        if state is CommitmentStatus.STOPPED:
            break
        if kind in ("stopped", "renewal_no"):
            state = CommitmentStatus.STOPPED
        elif kind == "suspended":
            state = CommitmentStatus.SUSPENDED
        elif kind == "resumed":
            state = CommitmentStatus.ACTIVE
    return state


def to_generate(
    first: date,
    periodicity: Periodicity,
    today: date,
    lead_days: int,
    done: set[date],
    state: CommitmentStatus,
) -> list[date]:
    """Échéances dont la dépense est à créer : actif, échéance dans `lead_days` jours au plus,
    pas encore générée. Une échéance passée oubliée est générée aussi (elle sera en retard)."""
    if state is not CommitmentStatus.ACTIVE:
        return []
    horizon = today + timedelta(days=lead_days)
    return [d for d in occurrences(first, periodicity, horizon) if d not in done]


def renewal_question_due(
    termination_deadline: date | None,
    reminder_days: int,
    today: date,
    answered: bool,
    state: CommitmentStatus,
) -> bool:
    """« Toujours utile ? » : à partir de `reminder_days` jours avant la date limite de
    résiliation, tant que le référent n'a pas répondu et que la date n'est pas passée."""
    if termination_deadline is None or answered or state is CommitmentStatus.STOPPED:
        return False
    return termination_deadline - timedelta(days=reminder_days) <= today <= termination_deadline


def pending_deadline(
    termination_deadline: date | None,
    periodicity: Periodicity,
    reminder_days: int,
    today: date,
    answered: set[date],
    state: CommitmentStatus,
) -> date | None:
    """Date limite de résiliation pour laquelle « Toujours utile ? » est à poser aujourd'hui :
    les dates limites se répètent à chaque période (une réponse « oui » renouvelle)."""
    if termination_deadline is None:
        return None
    horizon = today + timedelta(days=reminder_days)
    for deadline in occurrences(termination_deadline, periodicity, horizon):
        if renewal_question_due(deadline, reminder_days, today, deadline in answered, state):
            return deadline
    return None
