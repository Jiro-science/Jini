"""Paramètres statutaires (SPEC §7.1, §5.5, D31, D37) : catalogue et validation des valeurs.

Les **mécanismes** sont codés ici et dans les autres politiques ; les **valeurs** sont des données
saisies par la société (circuit 5.5 : décision liée, finance propose, Président valide, délai
d'opposition des fondateurs, ancrage immédiat). Aucune valeur n'est imposée par le code : la
colonne « SPEC » n'est qu'une suggestion provisoire affichée à la saisie, jamais appliquée.

Interface pure ; tests/test_policies_statutes.py en est la spécification (D24).
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum


class ValueKind(StrEnum):
    PERCENT = "percent"  # 0 à 100, deux décimales au plus
    DAYS = "days"  # nombre entier de jours
    YEARS = "years"
    DATE = "date"
    CHOICE = "choice"
    TEXT = "text"


@dataclass(frozen=True)
class Parameter:
    key: str
    kind: ValueKind
    choices: tuple[str, ...] = ()
    # Suggestion affichée à la saisie, jamais appliquée : valeur relevée dans les statuts et le
    # pacte du 28/10/2025 (porteur, 18/11/2026 : « les statuts seront modifiés et améliorés »).
    suggestion: str | None = None


# Règles de répartition des dividendes connues du mécanisme (`policies.dividends`).
DIVIDEND_RULES = ("pro_rata_shares", "pro_rata_paid_capital")

CATALOG: tuple[Parameter, ...] = (
    Parameter("principal_founder_status", ValueKind.TEXT),
    Parameter("share_categories", ValueKind.TEXT, suggestion="Actions non diluables"),
    # Porteur, 18/11/2026 : « mets libre actuellement » ; aucune suggestion (pacte art. 2.2 : 5 ans,
    # divergence notée pour les nouveaux statuts).
    Parameter("inalienability_end", ValueKind.DATE),
    # Porteur, 18/11/2026 : « cession libre ».
    Parameter("transfer_between_shareholders", ValueKind.CHOICE, ("free", "approval"), "free"),
    # Cession d'actions libre (porteur, 18/11/2026 : « mets libre actuellement »), sans
    # suggestion. Statuts art. 11 : deux tiers ; pacte art. 2.1 : unanimité (divergence notée).
    Parameter("third_party_approval_majority", ValueKind.PERCENT),
    Parameter("buyer_joins_pact", ValueKind.CHOICE, ("required", "optional"), "required"),
    Parameter(
        "preemption_order", ValueKind.TEXT, suggestion="Fondateurs, puis autres actionnaires"
    ),
    Parameter("preemption_days", ValueKind.DAYS),
    # Pacte art. 4.1 et 4.2 : sortie totale si un majoritaire cède tout, proportionnelle sinon.
    Parameter(
        "tag_along",
        ValueKind.CHOICE,
        ("total", "proportional", "total_and_proportional"),
        "total_and_proportional",
    ),
    Parameter("drag_along_threshold", ValueKind.PERCENT, suggestion="80"),
    Parameter(
        "capital_increase_rule",
        ValueKind.CHOICE,
        ("unanimity", "two_thirds", "simple_majority"),
        "unanimity",
    ),
    Parameter("legal_reserve_rate", ValueKind.PERCENT, suggestion="5"),
    # Plafond de la réserve légale, en pourcentage du capital social.
    Parameter("legal_reserve_cap", ValueKind.PERCENT, suggestion="10"),
    Parameter("dividend_rule", ValueKind.CHOICE, DIVIDEND_RULES, "pro_rata_shares"),
    Parameter("written_consultation_min_days", ValueKind.DAYS, suggestion="15"),
    Parameter(
        "written_consultation_no_answer", ValueKind.CHOICE, ("abstention", "against"), "abstention"
    ),
    Parameter(
        "president_election",
        ValueKind.TEXT,
        suggestion="Par les cofondateurs, pondérée par les actions non diluables",
    ),
    Parameter("president_term_years", ValueKind.YEARS, suggestion="4"),
    Parameter("founders_objection_days", ValueKind.DAYS, suggestion="7"),
    # Statuts du 28/10/2025, relevés pour la saisie (porteur, 18/11/2026).
    Parameter("ordinary_decision_majority", ValueKind.PERCENT, suggestion="50"),  # art. 24
    Parameter("extraordinary_decision_majority", ValueKind.PERCENT, suggestion="66.67"),  # 25
    Parameter("extraordinary_quorum_first_call", ValueKind.PERCENT, suggestion="25"),  # art. 25
    Parameter("extraordinary_quorum_second_call", ValueKind.PERCENT, suggestion="20"),  # 25
    Parameter("initial_payment_minimum", ValueKind.PERCENT, suggestion="25"),  # art. 9
    Parameter("payment_deadline_years", ValueKind.YEARS, suggestion="3"),  # art. 9
    Parameter("guarantee_approval_majority", ValueKind.PERCENT, suggestion="50"),  # art. 16
    Parameter("heirs_opposition_days", ValueKind.DAYS, suggestion="30"),  # art. 11.4
    # Pacte du 28/10/2025.
    Parameter("non_compete_years", ValueKind.YEARS, suggestion="2"),  # art. 5.1
    Parameter("pact_duration_years", ValueKind.YEARS, suggestion="7"),  # art. 6.1
    # Porteur, 18/11/2026 : accord unanime suggéré, méthode à confirmer (policies.in_kind).
    Parameter(
        "in_kind_valuation",
        ValueKind.CHOICE,
        ("unanimous_agreement", "contribution_auditor", "independent_expert", "invoice_or_quote"),
        "unanimous_agreement",
    ),
)
BY_KEY = {parameter.key: parameter for parameter in CATALOG}
MAX_TEXT = 500
_PERCENT = re.compile(r"^\d{1,3}(\.\d{1,2})?$")
_COUNT = re.compile(r"^\d{1,4}$")


def normalize(key: str, raw: str) -> str | None:
    """Valeur canonique à enregistrer, ou None si elle ne convient pas au paramètre."""
    parameter = BY_KEY.get(key)
    if parameter is None:
        return None
    value = " ".join(raw.split())
    match parameter.kind:
        case ValueKind.PERCENT:
            value = value.replace(",", ".")
            if not _PERCENT.match(value):
                return None
            try:
                number = Decimal(value)
            except InvalidOperation:
                return None
            return format(number.normalize(), "f") if 0 <= number <= 100 else None
        case ValueKind.DAYS | ValueKind.YEARS:
            if not _COUNT.match(value) or int(value) == 0:
                return None
            return str(int(value))
        case ValueKind.DATE:
            try:
                return date.fromisoformat(value).isoformat()
            except ValueError:
                return None
        case ValueKind.CHOICE:
            return value if value in parameter.choices else None
        case ValueKind.TEXT:
            return value if 2 <= len(value) <= MAX_TEXT else None
