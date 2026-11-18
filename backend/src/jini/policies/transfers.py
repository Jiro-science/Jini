"""Cessions d'actions (SPEC §6.B, §7.1) : libres sauf ce que les statuts prévoient.

Porteur, 18/11/2026 : « c'est cession libre ». Une cession ne demande donc pas d'agrément par
défaut ; une décision effective n'est exigée que si un paramètre statutaire en vigueur le prévoit :
- `transfer_between_shareholders` = `approval` : agrément ;
- `inalienability_end` : avant cette date, accord (décision) ;
- `third_party_approval_majority` défini et acquéreur pas encore actionnaire : agrément.
Si `buyer_joins_pact` = `required`, un nouvel actionnaire joint son adhésion au pacte
(justificatif). Le cédant ne cède jamais plus que ses actions effectives (vérifié ailleurs).
Interface pure ; tests/test_policies_transfers.py en est la spécification.
"""

from dataclasses import dataclass
from datetime import date

from jini.policies.common import PolicyDecision, allow, block


@dataclass(frozen=True)
class Rules:
    between: str | None = None
    inalienability_end: date | None = None
    third_party_majority: str | None = None
    pact: str | None = None


@dataclass(frozen=True)
class Transfer:
    on: date
    buyer_is_shareholder: bool
    # None sans décision liée ; sinon si elle est effective.
    decision_effective: bool | None
    files: int


def decision_needed(rules: Rules, transfer: Transfer) -> str | None:
    if rules.inalienability_end is not None and transfer.on < rules.inalienability_end:
        return "Cession pendant l'inaliénabilité : lier la décision d'accord"
    if rules.between == "approval":
        return "Les statuts soumettent la cession à agrément : lier la décision"
    if not transfer.buyer_is_shareholder and rules.third_party_majority is not None:
        return "Cession à un tiers : lier la décision d'agrément"
    return None


def may_transfer(rules: Rules, transfer: Transfer) -> PolicyDecision:
    needed = decision_needed(rules, transfer)
    if needed and transfer.decision_effective is None:
        return block(needed)
    if transfer.decision_effective is False:
        return block("La décision liée n'est pas encore effective")
    if not transfer.buyer_is_shareholder and rules.pact == "required" and transfer.files < 1:
        return block("Joindre l'adhésion de l'acquéreur au pacte")
    return allow()
