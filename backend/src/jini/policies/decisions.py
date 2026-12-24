"""Registre des décisions : qui inscrit, qui confirme (§5.4, §5.1, ADR-0017, D24).

Le pouvoir ne s'attribue pas dans Jini. Une décision votée hors de l'outil est **inscrite** par
une personne `president` ou `finance` :
- inscrite par le **Président**, elle prend effet **tout de suite**, sans confirmation (décision
  du porteur du 10 novembre 2026) ;
- inscrite par la **finance**, elle doit être **confirmée par le Président** ;
- la **présidence** (nomination ou fin) est inscrite par un **fondateur**, y compris pour
  lui-même, et **confirmée par un autre fondateur** (décision du porteur du 10 novembre 2026).
Les fonctions et qualités qu'elle prévoit en découlent à l'effet, sans délai d'opposition.

Interface pure : on lui donne l'organisation en place, l'auteur de l'inscription et la décision ;
elle répond « autorisé », « qui peut confirmer », ou « bloqué » avec un motif. Les tableaux de
cas de tests/test_policies_decisions.py en sont la spécification.

Règles :
- Inscrire : `president` ou `finance` (un fondateur pour la présidence) ; confirmer :
  `president` (un autre fondateur pour la présidence) ; jamais l'administrateur technique, même
  s'il cumule une de ces fonctions ou qualités (aucun rôle dans les pouvoirs).
- **Droits d'un rôle** (porteur, 18/11/2026) : inscrits par le Président, la finance ou un
  fondateur, et **toujours confirmés par un autre fondateur**, jamais par le Président seul.
- Personne ne confirme sa propre inscription, ni une décision qui le nomme ou met fin à sa
  fonction (§5.1).
- Personne d'éligible → blocage et alerte, jamais de confirmation automatique.
- Une décision ne nomme qu'aux fonctions de direction (`president`, `finance`,
  `department_head`, `general_manager`) ; les employés sont inscrits par l'administrateur
  technique, sans décision.
"""

import uuid
from dataclasses import dataclass, field
from enum import StrEnum

from jini.identity.roles import SENSITIVE_ROLES, Capacity, Function
from jini.policies.common import PolicyDecision, allow, block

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
    # Fin d'une qualité (un associé sort du capital, un fondateur part), par décision.
    END_CAPACITY = "end_capacity"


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
    # Accorde ou retire des droits à un rôle (porteur, 18/11/2026) : toujours confirmée par un
    # fondateur, jamais par le Président seul (`policies.role_rights`).
    changes_rights: bool = False

    @property
    def beneficiaries(self) -> frozenset[uuid.UUID]:
        return frozenset(effect.person_id for effect in self.effects)

    @property
    def concerns_presidency(self) -> bool:
        """Nomination ou fin de la présidence : inscrite et confirmée par des fondateurs."""
        return any(effect.function is Function.PRESIDENT for effect in self.effects)


@dataclass(frozen=True)
class Person:
    id: uuid.UUID
    functions: frozenset[Function] = field(default_factory=frozenset)
    capacities: frozenset[Capacity] = field(default_factory=frozenset)

    @property
    def is_founder(self) -> bool:
        return Capacity.FOUNDER in self.capacities and Function.TECH_ADMIN not in self.functions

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

    def founders(self) -> frozenset[uuid.UUID]:
        return frozenset(p.id for p in self.people if p.is_founder)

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
    if record.concerns_presidency:
        if not author.is_founder:
            return block("seul un fondateur inscrit la nomination ou la fin de la présidence")
    elif not author.records_decisions and not (record.changes_rights and author.is_founder):
        return block("seuls le Président et la finance inscrivent une décision")
    if not author.records_decisions and any(
        effect.function is not Function.PRESIDENT for effect in record.effects
    ):
        # Red team H1 : un fondateur inscrit la présidence ou les droits des rôles, jamais une
        # autre nomination glissée dans la même décision (elle passe par le Président).
        return block(
            "un fondateur n'inscrit que la présidence et les droits des rôles ; les autres "
            "nominations passent par le Président ou la finance"
        )
    malformed = _malformed(record)
    if malformed:
        return block(malformed)
    return allow()


def confirmation_required(
    organisation: Organisation, recorder_id: uuid.UUID, record: DecisionRecord
) -> bool:
    """La présidence et les droits des rôles sont toujours confirmés par un fondateur (un autre
    que l'auteur) ; une autre décision inscrite par le Président prend effet tout de suite ;
    celle de la finance attend le Président."""
    if record.concerns_presidency or record.changes_rights:
        return True
    return recorder_id not in organisation.presidents()


def alerts_founders(recorder_id: uuid.UUID, record: DecisionRecord) -> bool:
    """Tous les fondateurs sont prévenus (porteur, 22/12/2026, audit E4) quand l'auteur se
    nomme lui-même, ou qu'un rôle sensible est donné ou retiré : l'effet reste immédiat, mais
    personne ne se donne un rôle sans que les fondateurs le voient."""
    if recorder_id in record.beneficiaries:
        return True
    return any(
        effect.function in SENSITIVE_ROLES or effect.capacity in SENSITIVE_ROLES
        for effect in record.effects
    )


def eligible_confirmers(
    organisation: Organisation, recorder_id: uuid.UUID, record: DecisionRecord
) -> PolicyDecision:
    if record.concerns_presidency or record.changes_rights:
        candidates, who = organisation.founders(), "fondateur"
    else:
        candidates, who = organisation.presidents(), "Président"
    eligible = candidates - {recorder_id} - record.beneficiaries
    if not eligible:
        return block(
            f"aucun {who} pour confirmer (hors auteur de l'inscription et personnes "
            "nommées) : décision bloquée, alerte"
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
    return block("seul l'administrateur technique inscrit un employé")


def may_move_employee(author: Person, person: Person, *, decided: bool) -> PolicyDecision:
    """Rattacher à un autre pôle : un employé sans pouvoir ni qualité, jamais soi-même.
    `decided` : rattachement venu d'une décision ou de l'initialisation, ou plusieurs pôles."""
    if Function.TECH_ADMIN not in author.functions:
        return block("Seul l'administrateur technique rattache un employé")
    if author.id == person.id:
        return block("Personne ne change son propre pôle")
    if person.functions != {Function.EMPLOYEE} or person.capacities or decided:
        return block("Le pôle de cette personne vient d'une décision du registre")
    return allow()
