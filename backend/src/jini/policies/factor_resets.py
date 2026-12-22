"""Réinitialisation des facteurs d'une personne qui les a tous perdus (ADR-0014, ADR-0052, #70).

- **Qui ouvre et exécute** : l'administrateur technique, jamais la personne concernée.
- **Qui confirme l'identité** (face à face ou visio) :
  - le **Président**, pour une personne sans rôle sensible ;
  - **deux fondateurs non concernés**, pour un rôle sensible ou si la personne est le Président.
- **Jamais une seule personne** : celui qui ouvre n'est jamais compté parmi ceux qui confirment,
  et celui qui exécute n'a pas confirmé. Comme pour les décisions (ADR-0017), un administrateur
  technique ne confirme pas, même s'il est aussi Président ou fondateur.
- Une demande vaut **24 heures** (choix prudent, ADR-0052) : passé ce délai, il faut en ouvrir
  une nouvelle et confirmer de nouveau.
- Personne d'éligible pour confirmer → blocage, jamais de réinitialisation automatique (§5.1).

Interface pure ; les tableaux de cas de tests/test_policies_factor_resets.py en sont la
spécification (D24).
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

from jini.identity.roles import SENSITIVE_ROLES, Capacity, Function
from jini.policies.common import PolicyDecision, allow, block

VALIDITY = timedelta(hours=24)


class Check(StrEnum):
    """Comment l'identité a été vérifiée (SPEC §10.3)."""

    IN_PERSON = "in_person"
    VIDEO = "video"


class Status(StrEnum):
    WAITING = "waiting"
    READY = "ready"
    EXECUTED = "executed"
    EXPIRED = "expired"


@dataclass(frozen=True)
class Member:
    id: uuid.UUID
    functions: frozenset[Function] = field(default_factory=frozenset)
    capacities: frozenset[Capacity] = field(default_factory=frozenset)

    @property
    def tech_admin(self) -> bool:
        return Function.TECH_ADMIN in self.functions

    @property
    def sensitive(self) -> bool:
        held: set[Function | Capacity] = {*self.functions, *self.capacities}
        return bool(held & SENSITIVE_ROLES)

    @property
    def president(self) -> bool:
        return Function.PRESIDENT in self.functions

    @property
    def founder(self) -> bool:
        return Capacity.FOUNDER in self.capacities


@dataclass(frozen=True)
class Reset:
    person: Member
    opened_by: uuid.UUID
    opened_at: datetime
    confirmed_by: frozenset[uuid.UUID] = frozenset()
    executed: bool = False


def by_founders(person: Member) -> bool:
    """Deux fondateurs confirment pour un rôle sensible ou pour le Président."""
    return person.sensitive or person.president


def needed(person: Member) -> int:
    return 2 if by_founders(person) else 1


def may_open(opener: Member, person: Member) -> PolicyDecision:
    if opener.id == person.id:
        return block("personne ne réinitialise ses propres facteurs")
    if not opener.tech_admin:
        return block("seul l'administrateur technique ouvre une réinitialisation")
    return allow()


def eligible_confirmers(
    person: Member, opened_by: uuid.UUID, organisation: Iterable[Member]
) -> PolicyDecision:
    """Personnes qui peuvent confirmer l'identité ; bloqué s'il n'y en a pas assez."""
    excluded = {person.id, opened_by}
    others = [m for m in organisation if m.id not in excluded and not m.tech_admin]
    if by_founders(person):
        founders = frozenset(m.id for m in others if m.founder)
        if len(founders) < 2:
            return block("il faut deux fondateurs non concernés pour confirmer")
        return allow(founders)
    presidents = frozenset(m.id for m in others if m.president)
    if not presidents:
        return block("aucun Président pour confirmer")
    return allow(presidents)


def status(reset: Reset, organisation: Iterable[Member], at: datetime) -> Status:
    if reset.executed:
        return Status.EXECUTED
    if at >= reset.opened_at + VALIDITY:
        return Status.EXPIRED
    eligible = eligible_confirmers(reset.person, reset.opened_by, organisation).eligible
    if len(reset.confirmed_by & eligible) >= needed(reset.person):
        return Status.READY
    return Status.WAITING


def may_confirm(
    confirmer: uuid.UUID, reset: Reset, organisation: Iterable[Member], at: datetime
) -> PolicyDecision:
    members = tuple(organisation)
    current = status(reset, members, at)
    if current is not Status.WAITING:
        return block("cette réinitialisation n'attend plus de confirmation")
    if confirmer in reset.confirmed_by:
        return block("une même personne ne confirme qu'une fois")
    decision = eligible_confirmers(reset.person, reset.opened_by, members)
    if confirmer not in decision.eligible:
        return block("vous ne pouvez pas confirmer cette réinitialisation")
    return allow()


def may_execute(
    executor: Member, reset: Reset, organisation: Iterable[Member], at: datetime
) -> PolicyDecision:
    if executor.id == reset.person.id:
        return block("personne ne réinitialise ses propres facteurs")
    if not executor.tech_admin:
        return block("seul l'administrateur technique exécute une réinitialisation")
    if executor.id in reset.confirmed_by:
        return block("celui qui a confirmé l'identité n'exécute pas")
    if status(reset, organisation, at) is not Status.READY:
        return block("l'identité n'a pas encore été confirmée")
    return allow()
