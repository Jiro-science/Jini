"""Déblocage d'une personne qui a perdu tous ses facteurs (ADR-0014, ADR-0052, #70).

Décision du porteur (22/12/2026), version simple : **le Président ou un fondateur** débloque la
personne en une fois, après avoir vérifié lui-même son identité en face à face ou en visio.
Deux personnes restent impliquées (la personne bloquée et celui qui débloque) ; **personne ne se
débloque soi-même**. L'administrateur technique n'y a pas de rôle.

Interface pure ; les tableaux de cas de tests/test_policies_factor_resets.py en sont la
spécification (D24).
"""

import uuid
from dataclasses import dataclass, field
from enum import StrEnum

from jini.identity.roles import SENSITIVE_ROLES, Capacity, Function
from jini.policies.common import PolicyDecision, allow, block


class Check(StrEnum):
    """Comment l'identité a été vérifiée (SPEC §10.3)."""

    IN_PERSON = "in_person"
    VIDEO = "video"


@dataclass(frozen=True)
class Member:
    id: uuid.UUID
    functions: frozenset[Function] = field(default_factory=frozenset)
    capacities: frozenset[Capacity] = field(default_factory=frozenset)

    @property
    def sensitive(self) -> bool:
        held: set[Function | Capacity] = {*self.functions, *self.capacities}
        return bool(held & SENSITIVE_ROLES)

    @property
    def unlocks(self) -> bool:
        return Function.PRESIDENT in self.functions or Capacity.FOUNDER in self.capacities


def may_reset(actor: Member, person: Member) -> PolicyDecision:
    if actor.id == person.id:
        return block("personne ne se débloque soi-même")
    if not actor.unlocks:
        return block("seuls le Président et les fondateurs débloquent une personne")
    return allow()
