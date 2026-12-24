"""Dividendes (SPEC §6.B, RG-09) : réserve légale d'abord, puis répartition selon les statuts.

Rien n'est figé dans le code :
- le **taux** et le **plafond** de la réserve légale, et la **règle de répartition**, sont des
  paramètres statutaires (§7.1) ; tant que l'un manque, aucune distribution n'est possible
  (porteur, 17/11/2026) ;
- la **dotation** et le **montant distribué** sont ceux votés par l'assemblée : Jini vérifie que
  la dotation atteint le minimum légal (taux x bénéfice, dans la limite du plafond) et que le
  montant ne dépasse pas le distribuable ;
- la répartition suit la règle choisie, d'après la situation **à la date de la décision** ;
  une part qui ne tombe pas juste au franc près est signalée et bloque (jamais d'arrondi), avec
  le montant exact le plus proche.

Interface pure ; tests/test_policies_dividends.py en est la spécification (D24).
"""

import math
import uuid
from dataclasses import dataclass, replace
from decimal import Decimal

from jini.policies.common import PolicyDecision, allow, block
from jini.policies.statutes import DIVIDEND_RULES

HUNDRED = Decimal(100)
# Une distribution refusée, annulée ou remplacée ne compte plus.
ENDED = frozenset({"rejected", "cancelled", "corrected"})


@dataclass(frozen=True)
class Holding:
    shareholder: uuid.UUID
    shares: int
    paid_xaf: Decimal


@dataclass(frozen=True)
class Statutes:
    reserve_rate: Decimal | None
    reserve_cap: Decimal | None
    rule: str | None


@dataclass(frozen=True)
class Proposal:
    profit_xaf: Decimal
    # Report à nouveau et réserves distribuables antérieures, votés avec la décision.
    retained_xaf: Decimal
    share_capital_xaf: Decimal
    reserve_before_xaf: Decimal
    reserve_allocation_xaf: Decimal
    amount_xaf: Decimal


@dataclass(frozen=True)
class Recorded:
    """Une distribution déjà enregistrée, et celle qu'elle corrige."""

    id: uuid.UUID
    decision: uuid.UUID
    fiscal_year: int
    status: str
    corrects: uuid.UUID | None = None


def with_corrections(recorded: list[Recorded]) -> list[Recorded]:
    """Une distribution effective est « corrigée » dès que sa correction est effective."""
    replaced = {r.corrects for r in recorded if r.corrects and r.status == "effective"}
    return [
        replace(r, status="corrected") if r.id in replaced and r.status == "effective" else r
        for r in recorded
    ]


def may_correct(target: uuid.UUID, recorded: list[Recorded]) -> PolicyDecision:
    """Une correction liée, une à la fois, d'une distribution effective (RG-51). Avant l'effet,
    un refus ou une opposition suffit."""
    known = with_corrections(recorded)
    if not any(r.id == target and r.status == "effective" for r in known):
        return block("Seule une distribution effective se corrige")
    if any(r.corrects == target and r.status not in ENDED for r in known):
        return block("Une correction de cette distribution attend déjà")
    return allow()


def may_record(
    decision: uuid.UUID,
    fiscal_year: int,
    recorded: list[Recorded],
    corrects: uuid.UUID | None = None,
) -> PolicyDecision:
    """Une seule distribution par décision et par exercice (RG-51)."""
    if corrects is not None:
        correctable = may_correct(corrects, recorded)
        if not correctable.allowed:
            return correctable
    for r in with_corrections(recorded):
        same = r.decision == decision and r.fiscal_year == fiscal_year
        if same and r.id != corrects and r.status not in ENDED:
            return block("Cette décision a déjà sa distribution pour cet exercice")
    return allow()


def missing(statutes: Statutes) -> list[str]:
    """Paramètres statutaires à saisir avant toute distribution."""
    keys = {
        "legal_reserve_rate": statutes.reserve_rate,
        "legal_reserve_cap": statutes.reserve_cap,
        "dividend_rule": statutes.rule,
    }
    return [key for key, value in keys.items() if value is None]


def reserve_room(proposal: Proposal, cap: Decimal) -> Decimal:
    """Ce qui reste à doter avant d'atteindre le plafond (en % du capital social)."""
    return max(proposal.share_capital_xaf * cap / HUNDRED - proposal.reserve_before_xaf, Decimal(0))


def minimum_reserve(proposal: Proposal, rate: Decimal, cap: Decimal) -> Decimal:
    base = max(proposal.profit_xaf, Decimal(0)) * rate / HUNDRED
    return min(base, reserve_room(proposal, cap))


def distributable(proposal: Proposal) -> Decimal:
    return proposal.profit_xaf + proposal.retained_xaf - proposal.reserve_allocation_xaf


def weights(rule: str, holdings: list[Holding]) -> dict[uuid.UUID, int]:
    """Poids de chaque associé selon la règle des statuts (poids nuls écartés)."""
    if rule == "pro_rata_paid_capital":
        found = {h.shareholder: int(h.paid_xaf) for h in holdings}
    else:
        found = {h.shareholder: h.shares for h in holdings}
    return {key: value for key, value in found.items() if value > 0}


def exact_step(shares: dict[uuid.UUID, int]) -> int:
    """Plus petit montant qui se répartit au franc près (toute répartition exacte en est un
    multiple)."""
    total = sum(shares.values())
    step = 1
    for weight in shares.values():
        step = math.lcm(step, total // math.gcd(total, weight))
    return step


def split(amount: Decimal, shares: dict[uuid.UUID, int]) -> dict[uuid.UUID, Decimal] | None:
    """Part de chacun, ou None si une part ne tombe pas juste au franc près."""
    total = sum(shares.values())
    if total == 0 or amount != amount.to_integral_value():
        return None
    parts: dict[uuid.UUID, Decimal] = {}
    for shareholder, weight in shares.items():
        numerator = int(amount) * weight
        if numerator % total:
            return None
        parts[shareholder] = Decimal(numerator // total)
    return parts


def check(proposal: Proposal, statutes: Statutes, holdings: list[Holding]) -> PolicyDecision:
    rate, cap, rule = statutes.reserve_rate, statutes.reserve_cap, statutes.rule
    if rate is None or cap is None or rule is None:
        return block("Saisir d'abord la réserve légale et la règle de répartition (statuts)")
    if rule not in DIVIDEND_RULES:
        return block("Règle de répartition inconnue")
    if proposal.amount_xaf <= 0:
        return block("Le montant distribué doit être positif")
    if proposal.reserve_allocation_xaf < minimum_reserve(proposal, rate, cap):
        return block("La dotation à la réserve légale est inférieure au minimum")
    if proposal.reserve_allocation_xaf > reserve_room(proposal, cap):
        return block("La dotation dépasse le plafond de la réserve légale")
    if proposal.amount_xaf > distributable(proposal):
        return block("Le montant dépasse le bénéfice distribuable")
    shares = weights(rule, holdings)
    if not shares:
        return block("Aucun associé à la date de la décision")
    if split(proposal.amount_xaf, shares) is None:
        return block("Le montant ne se répartit pas au franc près")
    return allow()


def nearest_exact(amount: Decimal, shares: dict[uuid.UUID, int]) -> Decimal | None:
    """Montant exact le plus proche, sans dépasser le montant voté."""
    if not shares:
        return None
    step = exact_step(shares)
    nearest = (int(amount) // step) * step
    return Decimal(nearest) if nearest > 0 else None
