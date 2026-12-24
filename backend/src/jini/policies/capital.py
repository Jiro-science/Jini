"""Circuit des mouvements de capital (SPEC §5.2, D20, D22, D29, D30, RG-04, RG-05, RG-11).

Un seul circuit pour tous les mouvements (souscription, libération, cession, apport, correction) :
1. **proposition** par une personne de la fonction finance qui n'est pas partie au mouvement ;
   finance vacante (ou toute partie) : recours au Président non partie (D30) ; sinon blocage ;
2. **validation** par un Président qui n'est ni l'auteur ni partie ; s'il n'y en a pas, par une
   autre personne de la finance, ni auteur ni partie (« l'autre valide, avec un second membre du
   pôle finance ») ; sinon blocage et alerte, jamais de validation automatique (§5.1) ;
3. **opposition** motivée de tout fondateur pendant le délai : le mouvement est suspendu jusqu'à
   une décision du registre. Si elle lève l'opposition, un nouveau délai, plus court, court à
   partir de la levée, sans jamais raccourcir le premier ; une nouvelle opposition motivée reste
   possible (porteur, 24/12/2026) ;
4. **effectif** à l'issue du délai, sans suspension.

Réglable (porteur, 18/11/2026) : qui valide et combien de personnes (`policies.circuits`,
réglage `capital`). Tant que toutes les validations exigées ne sont pas réunies, chacune est
un **visa** (`endorsed`) ; la dernière valide le mouvement et ouvre le délai d'opposition.
Par défaut : une validation, comme ci-dessus.

Une saisie ne porte pas de date future (RG-46), et son montant est actions par prix quand le
prix par action est rempli (RG-47).

Un refus de validation et une opposition exigent un motif (RG-11). Interface pure ; les tableaux de
cas de tests/test_policies_capital.py en sont la spécification (D24).
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from jini.policies import circuits
from jini.policies.common import PolicyDecision, allow, block


class MovementStatus(StrEnum):
    PROPOSED = "proposed"
    REJECTED = "rejected"
    # Validé, dans le délai d'opposition.
    VALIDATED = "validated"
    SUSPENDED = "suspended"
    # Annulé par une décision du registre après une opposition (définitif).
    CANCELLED = "cancelled"
    EFFECTIVE = "effective"


class EventKind(StrEnum):
    # Visa : une validation exigée parmi plusieurs, avant la dernière (circuit réglable).
    ENDORSED = "endorsed"
    VALIDATED = "validated"
    REJECTED = "rejected"
    OPPOSED = "opposed"
    # Décision du registre sur un mouvement suspendu : levée (nouveau délai) ou annulation.
    LIFTED = "lifted"
    CANCELLED = "cancelled"
    EFFECTIVE = "effective"


@dataclass(frozen=True)
class Holders:
    """Personnes qui exercent, au moment de l'action, chaque rôle utile au circuit."""

    presidents: frozenset[uuid.UUID]
    finance: frozenset[uuid.UUID]
    founders: frozenset[uuid.UUID]
    general_managers: frozenset[uuid.UUID] = frozenset()
    rules: circuits.Rules | None = None

    def pools(self) -> dict[str, frozenset[uuid.UUID]]:
        return {
            "president": self.presidents,
            "finance": self.finance,
            "founder": self.founders,
            "general_manager": self.general_managers,
        }


# Circuit de la SPEC (§5.2) : un Président ni auteur ni partie, sinon une autre personne de la
# finance ; seule la personne impliquée est écartée (D30).
DEFAULT_RULES = circuits.Rules(
    (circuits.make_step(("president", "finance")),), skip_conflicted_pool=False
)


@dataclass(frozen=True)
class MovementEvent:
    kind: EventKind
    actor: uuid.UUID | None
    at: datetime


@dataclass(frozen=True)
class ObjectionPeriod:
    """Délais d'opposition (D29), réglés séparément : après la validation, après une levée."""

    initial: timedelta
    after_lift: timedelta


@dataclass(frozen=True)
class Movement:
    proposer: uuid.UUID
    # Comptes des associés concernés (bénéficiaire, cédant) : ils ne valident jamais.
    parties: frozenset[uuid.UUID]
    events: tuple[MovementEvent, ...] = ()


def eligible_proposers(parties: Iterable[uuid.UUID], holders: Holders) -> frozenset[uuid.UUID]:
    parties = frozenset(parties)
    finance = holders.finance - parties
    return finance if finance else holders.presidents - parties


def may_propose(actor: uuid.UUID, parties: Iterable[uuid.UUID], holders: Holders) -> PolicyDecision:
    eligible = eligible_proposers(parties, holders)
    if not eligible:
        return block("Aucune personne éligible pour proposer ce mouvement (finance ou Président)")
    if actor not in eligible:
        return block("Seule la finance, non partie au mouvement, propose (recours : Président)")
    return allow(eligible)


def _progress(movement: Movement, holders: Holders) -> circuits.Progress:
    endorsements = tuple(
        e.actor for e in movement.events if e.kind is EventKind.ENDORSED and e.actor is not None
    )
    return circuits.progress(
        holders.rules or DEFAULT_RULES,
        holders.pools(),
        movement.parties | {movement.proposer},
        endorsements,
        False,
    )


def eligible_validators(movement: Movement, holders: Holders) -> frozenset[uuid.UUID]:
    return _progress(movement, holders).waiting


def completes(movement: Movement, holders: Holders, actor: uuid.UUID) -> bool:
    """La validation de `actor` est-elle la dernière exigée (sinon : un visa) ?"""
    events = (*movement.events, MovementEvent(EventKind.ENDORSED, actor, datetime.min))
    return _progress(Movement(movement.proposer, movement.parties, events), holders).done


def status(movement: Movement, now: datetime, period: ObjectionPeriod) -> MovementStatus:
    kinds = [event.kind for event in movement.events]
    if EventKind.REJECTED in kinds:
        return MovementStatus.REJECTED
    if EventKind.CANCELLED in kinds:
        return MovementStatus.CANCELLED
    # Suspendu tant que la dernière opposition n'a pas été levée par une décision.
    last_opposed = max((i for i, k in enumerate(kinds) if k is EventKind.OPPOSED), default=-1)
    last_lifted = max((i for i, k in enumerate(kinds) if k is EventKind.LIFTED), default=-1)
    if last_opposed > last_lifted:
        return MovementStatus.SUSPENDED
    if EventKind.EFFECTIVE in kinds:
        return MovementStatus.EFFECTIVE
    if EventKind.VALIDATED in kinds:
        return MovementStatus.VALIDATED
    return MovementStatus.PROPOSED


def objection_until(movement: Movement, now: datetime, period: ObjectionPeriod) -> datetime | None:
    """Fin du délai d'opposition d'un mouvement validé ; None s'il n'est pas ouvert.

    Une levée ouvre un nouveau délai, mais ne fait jamais finir le premier plus tôt."""
    if status(movement, now, period) is not MovementStatus.VALIDATED:
        return None
    ends = [e.at + period.initial for e in movement.events if e.kind is EventKind.VALIDATED]
    ends += [e.at + period.after_lift for e in movement.events if e.kind is EventKind.LIFTED]
    return max(ends)


def may_validate(
    actor: uuid.UUID, movement: Movement, holders: Holders, now: datetime, period: ObjectionPeriod
) -> PolicyDecision:
    """Valider ou refuser : même éligibilité (§5.1)."""
    if status(movement, now, period) is not MovementStatus.PROPOSED:
        return block("Ce mouvement n'attend plus de validation")
    eligible = eligible_validators(movement, holders)
    if not eligible:
        return block("Aucun valideur éligible : mouvement bloqué, alerte envoyée")
    if actor not in eligible:
        return block("Validation réservée au Président (ou à la finance), ni auteur ni partie")
    return allow(eligible)


def may_oppose(
    actor: uuid.UUID, movement: Movement, holders: Holders, now: datetime, period: ObjectionPeriod
) -> PolicyDecision:
    if actor not in holders.founders:
        return block("Seul un fondateur peut s'opposer")
    if status(movement, now, period) is not MovementStatus.VALIDATED:
        return block("Opposition possible seulement pendant le délai, après la validation")
    end = objection_until(movement, now, period)
    if end is None or now >= end:
        return block("Le délai d'opposition est écoulé")
    return allow({actor})


def becomes_effective(movement: Movement, now: datetime, period: ObjectionPeriod) -> bool:
    """Validé, délai écoulé, sans opposition : à rendre effectif (et à ancrer, RG-32)."""
    end = objection_until(movement, now, period)
    return end is not None and now >= end


def may_resolve(movement: Movement, now: datetime, period: ObjectionPeriod) -> PolicyDecision:
    """Une décision du registre lève ou annule un mouvement suspendu, et lui seul (§5.2)."""
    if status(movement, now, period) is not MovementStatus.SUSPENDED:
        return block("Seul un mouvement suspendu par une opposition se lève ou s'annule")
    return allow()


def may_date(occurred_on: date, today: date) -> PolicyDecision:
    """RG-46 : un mouvement constate ce qui a eu lieu."""
    if occurred_on > today:
        return block("Un mouvement de capital ne peut pas être daté du futur.")
    return allow()


def may_amount(
    kind: str, shares: int, unit_price: Decimal | None, amount: Decimal
) -> PolicyDecision:
    """RG-47 : prix rempli → montant exact, sans arrondi ; prix vide → montant libre.
    Une libération ne porte pas d'actions : son montant est ce qui est versé. Une correction qui
    retire des actions porte un montant positif."""
    if unit_price is None or kind == "capital_payment":
        return allow()
    expected = abs(shares) * unit_price
    if amount != expected:
        return block(f"Montant attendu : {expected}, pour {abs(shares)} actions à {unit_price}.")
    return allow()
