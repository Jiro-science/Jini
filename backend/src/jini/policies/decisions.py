"""Registre des décisions : qui inscrit, qui confirme (§5.4, §5.1, ADR-0017, D24).

Le pouvoir ne s'attribue pas dans Jini. Une décision votée hors de l'outil est **inscrite** par
une personne `president` ou `finance` :
- inscrite par le **Président**, elle prend effet **tout de suite**, sans confirmation (décision
  du porteur du 10 novembre 2026) ;
- inscrite par la **finance**, elle doit être **confirmée par le Président**.
Les fonctions et qualités qu'elle prévoit en découlent à l'effet, sans délai d'opposition.

Interface pure : on lui donne l'organisation en place, l'auteur de l'inscription et la décision ;
elle répond « autorisé », « qui peut confirmer », ou « bloqué » avec un motif. Les tableaux de
cas de tests/test_policies_decisions.py en sont la spécification.

Règles :
- Inscrire : `president` ou `finance` ; confirmer : `president` ; jamais l'administrateur
  technique, même s'il cumule une de ces fonctions (aucun rôle dans les pouvoirs).
- Personne ne confirme sa propre inscription ; le Président ne confirme pas une décision qui le
  nomme ou met fin à sa fonction (§5.1).
- Personne d'éligible → blocage et alerte, jamais de confirmation automatique.
- Une décision ne nomme qu'aux fonctions de direction (`president`, `finance`,
  `department_head`, `general_manager`) ; les employés sont inscrits par l'administrateur
  technique, sans décision.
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


# Fonctions qu'une décision peut nommer ou terminer.
NAMED_FUNCTIONS = frozenset(
    {Function.PRESIDENT, Function.FINANCE, Function.DEPARTMENT_HEAD, Function.GENERAL_MANAGER}
)
# Fonctions qui inscrivent et confirment les décisions.
RECORDING_FUNCTIONS = frozenset({Function.PRESIDENT, Function.FINANCE})


class EffectKind(StrEnum):
    APPOINT = "appoint"
    END_FUNCTION = "end_function"
    GRANT_CAPACITY = "grant_capacity"


@dataclass(frozen=True)
class Effect:
    """Ce que la décision prévoit pour une personne (nomination, fin de fonction, qualité)."""

    kind: EffectKind
    person_id: uuid.UUID
    function: Function | None = None
    capacity: Capacity | None = None


@dataclass(frozen=True)
class DecisionRecord:
    effects: tuple[Effect, ...] = ()

    @property
    def beneficiaries(self) -> frozenset[uuid.UUID]:
        return frozenset(effect.person_id for effect in self.effects)


@dataclass(frozen=True)
class Person:
    id: uuid.UUID
    functions: frozenset[Function] = field(default_factory=frozenset)
    capacities: frozenset[Capacity] = field(default_factory=frozenset)

    @property
    def records_decisions(self) -> bool:
        return (
            bool(self.functions & RECORDING_FUNCTIONS) and Function.TECH_ADMIN not in self.functions
        )


@dataclass(frozen=True)
class Organisation:
    """Fonctions en cours et qualités actives, à l'instant de la décision."""

    people: tuple[Person, ...]

    def find(self, person_id: uuid.UUID) -> Person | None:
        return next((p for p in self.people if p.id == person_id), None)

    def presidents(self) -> frozenset[uuid.UUID]:
        return frozenset(
            p.id
            for p in self.people
            if Function.PRESIDENT in p.functions and Function.TECH_ADMIN not in p.functions
        )


def _malformed(record: DecisionRecord) -> str | None:
    for effect in record.effects:
        if effect.kind in (EffectKind.APPOINT, EffectKind.END_FUNCTION):
            if effect.function not in NAMED_FUNCTIONS:
                return "une décision nomme ou met fin à une fonction de direction seulement"
        elif effect.capacity is None:
            return "qualité absente"
    return None


def may_record(author: Person, record: DecisionRecord) -> PolicyDecision:
    if not author.records_decisions:
        return block("seuls le Président et la finance inscrivent une décision")
    malformed = _malformed(record)
    if malformed:
        return block(malformed)
    return allow()


def confirmation_required(organisation: Organisation, recorder_id: uuid.UUID) -> bool:
    """Une décision inscrite par le Président prend effet tout de suite ; toute autre (finance)
    attend la confirmation du Président."""
    return recorder_id not in organisation.presidents()


def eligible_confirmers(
    organisation: Organisation, recorder_id: uuid.UUID, record: DecisionRecord
) -> PolicyDecision:
    eligible = organisation.presidents() - {recorder_id} - record.beneficiaries
    if not eligible:
        return block(
            "aucun Président pour confirmer (hors auteur de l'inscription et personnes "
            "nommées) : décision bloquée, alerte"
        )
    return allow(eligible)


def may_confirm(
    organisation: Organisation,
    recorder_id: uuid.UUID,
    record: DecisionRecord,
    confirmer_id: uuid.UUID,
) -> PolicyDecision:
    decision = eligible_confirmers(organisation, recorder_id, record)
    if confirmer_id in decision.eligible:
        return allow(decision.eligible)
    return block("cette personne ne peut pas confirmer cette décision")


def may_register_employee(author: Person) -> PolicyDecision:
    if Function.TECH_ADMIN in author.functions:
        return allow()
    return block("seul l'administrateur technique inscrit un employé (à la demande du Président)")
