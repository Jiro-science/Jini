"""Valorisation des apports en nature (SPEC §6.B) : la méthode est un paramètre statutaire.

Porteur, 18/11/2026 : « je ne sais pas, mets paramétrable » (suggestion : accord unanime des
associés). Selon la méthode en vigueur (`in_kind_valuation`) :
- `unanimous_agreement` : l'apport est lié à la décision effective qui constate l'accord ;
- `contribution_auditor`, `independent_expert`, `invoice_or_quote` : un justificatif au moins
  (rapport du commissaire aux apports ou de l'expert, facture ou devis) ;
- sans méthode en vigueur : aucun apport en nature n'est proposé (rien n'est supposé).
Interface pure ; tests/test_policies_in_kind.py en est la spécification.
"""

from jini.policies.common import PolicyDecision, allow, block

METHODS = ("unanimous_agreement", "contribution_auditor", "independent_expert", "invoice_or_quote")


def may_value(method: str | None, decision_effective: bool | None, files: int) -> PolicyDecision:
    """`decision_effective` : None sans décision liée, sinon si elle est effective."""
    if method is None:
        return block("Définir d'abord la méthode de valorisation des apports en nature (statuts)")
    if method not in METHODS:
        return block("Méthode de valorisation inconnue")
    if method == "unanimous_agreement":
        if decision_effective is None:
            return block("Lier la décision qui constate l'accord unanime des associés")
        if not decision_effective:
            return block("La décision liée n'est pas encore effective")
        return allow()
    if files < 1:
        return block("Joindre le rapport, la facture ou le devis qui fonde la valeur")
    return allow()
