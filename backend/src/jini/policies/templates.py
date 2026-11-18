"""Modèles de documents remplis par Jini (SPEC §6.H « Documents et modèles », D45, RG-28).

Un modèle est un texte versionné, avec des variables `{{ nom }}` que Jini remplit à partir de ses
données (noms, actions, prix, total calculé, dates). L'outil remplit des modèles, il ne rédige
pas le droit : tant qu'un modèle n'est pas **validé** (version liée à une décision du registre,
par exemple après relecture d'un avocat), chaque page porte « PROVISOIRE, à valider ».
Les modèles de départ ci-dessous sont des trames provisoires ; le Président publie ses versions.
Interface pure ; tests/test_policies_templates.py en est la spécification.
"""

import re
from dataclasses import dataclass

PLACEHOLDER = re.compile(r"\{\{\s*([a-z_]{2,40})\s*\}\}")
MAX_BODY = 20_000


@dataclass(frozen=True)
class Template:
    key: str
    title: str
    # Source des données : un mouvement de cession, ou une décision du registre.
    source: str
    variables: tuple[str, ...]
    body: str


SHARE_TRANSFER_VARIABLES = (
    "company_name",
    "company_address",
    "company_rccm",
    "company_capital_xaf",
    "seller",
    "buyer",
    "shares",
    "unit_price_xaf",
    "total_xaf",
    "transfer_date",
    "today",
)
DECISION_VARIABLES = (
    "company_name",
    "company_address",
    "company_rccm",
    "decision_title",
    "decision_date",
    "decision_form",
    "decision_summary",
    "decision_grounds",
    "participants",
    "today",
)

DEFAULTS: dict[str, Template] = {
    "share_transfer_act": Template(
        "share_transfer_act",
        "Acte de cession d'actions",
        "share_transfer",
        SHARE_TRANSFER_VARIABLES,
        """ACTE DE CESSION D'ACTIONS
{{ company_name }}, société par actions simplifiée au capital de {{ company_capital_xaf }} FCFA
Siège : {{ company_address }} - RCCM : {{ company_rccm }}

ENTRE LES SOUSSIGNÉS :
{{ seller }}, ci-après « le Cédant »,
ET
{{ buyer }}, ci-après « le Cessionnaire ».

IL A ÉTÉ CONVENU CE QUI SUIT :
Article 1 - Objet. Le Cédant cède au Cessionnaire, qui accepte, {{ shares }} actions de la
société {{ company_name }}.
Article 2 - Prix. La cession est consentie au prix de {{ unit_price_xaf }} FCFA par action, soit
un prix total de {{ total_xaf }} FCFA.
Article 3 - Date. La cession prend effet le {{ transfer_date }}, sous réserve des stipulations
des statuts et du pacte d'actionnaires.
Article 4 - Opposabilité. La cession sera signifiée à la société et inscrite au registre des
mouvements de titres.

Fait le {{ today }}, signé électroniquement dans Jini par chaque partie.""",
    ),
    "share_transfer_order": Template(
        "share_transfer_order",
        "Ordre de mouvement de titres",
        "share_transfer",
        SHARE_TRANSFER_VARIABLES,
        """ORDRE DE MOUVEMENT DE TITRES
Société : {{ company_name }} - RCCM : {{ company_rccm }}

Le soussigné {{ seller }} donne ordre à la société de transférer {{ shares }} actions de son
compte au compte de {{ buyer }}, au prix total de {{ total_xaf }} FCFA, avec effet au
{{ transfer_date }}.

Fait le {{ today }}, signé électroniquement dans Jini.""",
    ),
    "decision_minutes": Template(
        "decision_minutes",
        "Procès-verbal de décision",
        "decision",
        DECISION_VARIABLES,
        """PROCÈS-VERBAL DE DÉCISION
{{ company_name }} - Siège : {{ company_address }} - RCCM : {{ company_rccm }}

Décision : {{ decision_title }}
Date : {{ decision_date }} - Forme : {{ decision_form }}
Participants : {{ participants }}

Décision prise :
{{ decision_summary }}

Motifs :
{{ decision_grounds }}

Établi le {{ today }}, signé électroniquement dans Jini.""",
    ),
}


def variables_of(body: str) -> set[str]:
    return set(PLACEHOLDER.findall(body))


def valid_body(template: Template, body: str) -> str | None:
    """Une nouvelle version n'utilise que les variables connues de son modèle."""
    if not 20 <= len(body) <= MAX_BODY:
        return "Le texte du modèle fait de 20 à 20 000 caractères"
    unknown = variables_of(body) - set(template.variables)
    if unknown:
        return "Variable inconnue : " + ", ".join(sorted(unknown))
    return None


def fill(body: str, context: dict[str, str]) -> str:
    """Remplace chaque variable ; une valeur absente devient « [à compléter] »."""
    return PLACEHOLDER.sub(lambda m: context.get(m.group(1)) or "[à compléter]", body)


def xaf(amount: int) -> str:
    """Montant en FCFA, séparateur de milliers à la gabonaise (espace)."""
    return f"{amount:,}".replace(",", " ")
