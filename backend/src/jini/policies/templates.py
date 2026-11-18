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


_UNITS = (
    "zéro",
    "un",
    "deux",
    "trois",
    "quatre",
    "cinq",
    "six",
    "sept",
    "huit",
    "neuf",
    "dix",
    "onze",
    "douze",
    "treize",
    "quatorze",
    "quinze",
    "seize",
    "dix-sept",
    "dix-huit",
    "dix-neuf",
)
_TENS = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _below_hundred(n: int) -> str:
    if n < 20:
        return _UNITS[n]
    tens, unit = divmod(n, 10)
    if tens in (7, 9):  # soixante-dix…, quatre-vingt-dix…
        base = "soixante" if tens == 7 else "quatre-vingt"
        joiner = " et " if (tens == 7 and unit == 1) else "-"
        return f"{base}{joiner}{_UNITS[10 + unit]}"
    if tens == 8:
        return "quatre-vingts" if unit == 0 else f"quatre-vingt-{_UNITS[unit]}"
    if unit == 0:
        return _TENS[tens]
    return f"{_TENS[tens]}{' et ' if unit == 1 else '-'}{_UNITS[unit]}"


def _below_thousand(n: int, final: bool) -> str:
    hundreds, rest = divmod(n, 100)
    parts = []
    if hundreds:
        head = "cent" if hundreds == 1 else f"{_UNITS[hundreds]} cent"
        # « cents » prend un s s'il termine le nombre (deux cents, mais deux cent mille).
        if hundreds > 1 and rest == 0 and final:
            head += "s"
        parts.append(head)
    if rest:
        words = _below_hundred(rest)
        if words == "quatre-vingts" and not final:
            words = "quatre-vingt"
        parts.append(words)
    return " ".join(parts)


def in_words(amount: int) -> str:
    """Montant en toutes lettres (usage des actes : la somme écrite en chiffres et en lettres)."""
    if amount == 0:
        return "zéro"
    parts = []
    for size, singular, plural in (
        (10**9, "milliard", "milliards"),
        (10**6, "million", "millions"),
    ):
        count, amount = divmod(amount, size)
        if count:
            parts.append(
                # « millions », « milliards » sont des noms : deux cents millions.
                f"{_below_thousand(count, final=True)} {singular if count == 1 else plural}"
            )
    thousands, amount = divmod(amount, 1000)
    if thousands:
        parts.append("mille" if thousands == 1 else f"{_below_thousand(thousands, False)} mille")
    if amount:
        parts.append(_below_thousand(amount, final=True))
    return " ".join(parts)
