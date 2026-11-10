"""Circuit §5.4 : attribution des pouvoirs et des qualités (D33, D52, ADR-0017).

Interface pure (D24) : on lui donne l'organisation en place, l'auteur et l'opération ; elle
répond « autorisé ou non », « qui peut valider », ou « bloqué » avec un motif. Ni base, ni
réseau : les tableaux de cas de tests/test_policies_grants.py en sont la spécification.

Règles :
- **Proposition** : l'administrateur technique seul, toujours avec une décision liée (votée hors
  de Jini). Il ne peut jamais s'attribuer une fonction métier, un pouvoir de validation ni une
  qualité.
- **Validation** : le Président ; pour la nomination ou la fin de la présidence, la finance.
  Fin d'une fonction : comme l'attribution.
- **Principe commun §5.1** : personne ne valide sa propre opération ; la personne visée par
  l'attribution non plus (elle y est partie, comme au §5.2) ; l'administrateur technique ne
  valide jamais. Personne d'éligible → blocage et alerte, jamais de validation automatique.
- **Pas de délai d'opposition** (ADR-0017) : la décision est votée hors de Jini ; l'attribution
  prend effet à la validation, tracée et ancrée.
- **Inscription d'un employé sans pouvoir** : l'administrateur technique, à la demande du
  Président ou de la fonction RH, sans validation.
"""

import uuid
from dataclasses import dataclass, field
from enum import StrEnum

from jini.policies.common import PolicyDecision, allow, block


class Function(StrEnum):
    PRESIDENT = "president"
    GENERAL_MANAGER = "general_manager"
    FINANCE = "finance"
    DEPARTMENT_HEAD = "department_head"
    EMPLOYEE = "employee"
    TECH_ADMIN = "tech_admin"
    HR = "hr"


class Capacity(StrEnum):
    FOUNDER = "founder"
    EXTERNAL_SHAREHOLDER = "external_shareholder"


# Pouvoirs de validation attribuables par le circuit (la présidence a son propre cas).
APPROVAL_POWERS = frozenset({Function.FINANCE, Function.DEPARTMENT_HEAD, Function.GENERAL_MANAGER})


class GrantKind(StrEnum):
    POWER = "power"
    PRESIDENT_APPOINTMENT = "president_appointment"
    CAPACITY = "capacity"
    FUNCTION_END = "function_end"


@dataclass(frozen=True)
class Person:
    id: uuid.UUID
    functions: frozenset[Function] = field(default_factory=frozenset)
    capacities: frozenset[Capacity] = field(default_factory=frozenset)


@dataclass(frozen=True)
class Organisation:
    """Fonctions en cours et qualités actives, à l'instant de la décision."""

    people: tuple[Person, ...]

    def holders(self, function: Function) -> frozenset[uuid.UUID]:
        return frozenset(p.id for p in self.people if function in p.functions)

    def tech_admins(self) -> frozenset[uuid.UUID]:
        return self.holders(Function.TECH_ADMIN)


@dataclass(frozen=True)
class GrantRequest:
    kind: GrantKind
    target_id: uuid.UUID
    function: Function | None = None
    capacity: Capacity | None = None
    decision_id: uuid.UUID | None = None


def _approving_function(request: GrantRequest) -> Function:
    """Qui valide : la finance pour la présidence (nomination ou fin), le Président sinon."""
    if request.function is Function.PRESIDENT:
        return Function.FINANCE
    return Function.PRESIDENT


def _well_formed(request: GrantRequest) -> str | None:
    if request.decision_id is None:
        return "décision liée obligatoire (votée hors de Jini)"
    if request.kind is GrantKind.POWER and request.function not in APPROVAL_POWERS:
        return "un pouvoir attribuable est finance, responsable de pôle ou directeur général"
    if (
        request.kind is GrantKind.PRESIDENT_APPOINTMENT
        and request.function is not Function.PRESIDENT
    ):
        return "la nomination du Président porte sur la fonction president"
    if request.kind is GrantKind.CAPACITY and request.capacity is None:
        return "qualité absente"
    if request.kind is GrantKind.FUNCTION_END and request.function is None:
        return "fonction à terminer absente"
    return None


def may_propose(author: "Person", request: GrantRequest) -> PolicyDecision:
    if Function.TECH_ADMIN not in author.functions:
        return block("seul l'administrateur technique propose une attribution")
    if request.target_id == author.id and request.kind is not GrantKind.FUNCTION_END:
        return block("l'administrateur technique ne s'attribue ni fonction, ni pouvoir, ni qualité")
    malformed = _well_formed(request)
    if malformed:
        return block(malformed)
    return allow()


def eligible_approvers(
    organisation: Organisation, author_id: uuid.UUID, request: GrantRequest
) -> PolicyDecision:
    approving = _approving_function(request)
    excluded = {author_id, request.target_id} | organisation.tech_admins()
    eligible = organisation.holders(approving) - excluded
    if not eligible:
        return block(
            f"aucun valideur éligible ({approving} hors auteur, bénéficiaire et "
            "administrateur technique) : opération bloquée, alerte"
        )
    return allow(eligible)


def may_approve(
    organisation: Organisation,
    author_id: uuid.UUID,
    request: GrantRequest,
    approver_id: uuid.UUID,
) -> PolicyDecision:
    decision = eligible_approvers(organisation, author_id, request)
    if approver_id in decision.eligible:
        return allow(decision.eligible)
    return block("cette personne ne peut pas valider cette attribution")


def may_register_employee(author: Person) -> PolicyDecision:
    if Function.TECH_ADMIN in author.functions:
        return allow()
    return block("seul l'administrateur technique inscrit un employé (à la demande du Président)")
