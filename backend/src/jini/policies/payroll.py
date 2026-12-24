"""Paie (SPEC §6.J, RG-25 à RG-27) : contrôles avant de créer les fiches.

Jini ne calcule ni cotisation ni impôt. Il vérifie seulement que les montants du comptable se
tiennent : la bonne période, des personnes connues, rien qui manque, et net = brut - retenues.
Interface pure ; tests/test_policies_payroll.py en est la spécification.
"""

import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from jini.policies.common import PolicyDecision, allow, block

CONTRACT_TYPES = ("permanent", "fixed_term", "internship", "other")
ITEM_KINDS = ("bonus", "overtime", "absence", "leave", "advance")
# Unité de saisie de chaque élément : XAF, heures ou jours.
UNITS = {"bonus": "xaf", "advance": "xaf", "overtime": "hours", "absence": "days", "leave": "days"}
MAX_LINES = 30


def may_choose_month(month: date, today: date, start: date) -> PolicyDecision:
    """De la création de l'entreprise à douze mois d'avance (ADR-0057)."""
    if month < start.replace(day=1):
        return block("La paie commence en janvier 2025, à la création de TaxiPay.")
    if month > date(today.year + 1, today.month, 1):
        return block("Douze mois d'avance au plus.")
    return allow()


@dataclass(frozen=True)
class Row:
    """Une ligne du fichier du comptable. `lines` : les colonnes qu'il a ajoutées."""

    line: int
    reference: str
    name: str
    gross: Decimal | None
    deductions: Decimal | None
    net: Decimal | None
    lines: tuple[tuple[str, Decimal], ...] = ()
    unreadable: tuple[str, ...] = ()


@dataclass(frozen=True)
class Checked:
    row: Row
    user_id: uuid.UUID | None
    problems: tuple[str, ...] = field(default=())


def month(value: date) -> date:
    return value.replace(day=1)


def under_contract(hired_on: date, ended_on: date | None, period: date) -> bool:
    """La personne a travaillé au moins un jour du mois."""
    following = date(period.year + period.month // 12, period.month % 12 + 1, 1)
    return hired_on < following and (ended_on is None or ended_on >= period)


def check(rows: list[Row], people: dict[str, uuid.UUID]) -> list[Checked]:
    """Problèmes de chaque ligne. `people` : référence → personne attendue ce mois-ci."""
    seen: set[uuid.UUID] = set()
    result = []
    for row in rows:
        problems = [f"Montant illisible : {label}" for label in row.unreadable]
        user = people.get(row.reference)
        if user is None:
            problems.append("Personne inconnue ou sans contrat ce mois-ci")
        elif user in seen:
            problems.append("Personne présente deux fois")
        else:
            seen.add(user)
        amounts = {"brut": row.gross, "retenues": row.deductions, "net": row.net}
        missing = [label for label, value in amounts.items() if value is None]
        if missing and not row.unreadable:
            problems.append(f"Il manque : {', '.join(missing)}")
        if any(v is not None and v < 0 for v in amounts.values()):
            problems.append("Un montant est négatif")
        if (
            row.gross is not None
            and row.deductions is not None
            and row.net is not None
            and row.gross - row.deductions != row.net
        ):
            problems.append("Le net ne correspond pas au brut moins les retenues")
        if len(row.lines) > MAX_LINES:
            problems.append(f"{MAX_LINES} colonnes de détail au plus")
        result.append(Checked(row, user, tuple(problems)))
    return result


# --- Masse salariale (SPEC §3.3, porteur 20/12/2026) ---

# Décision du porteur (22/12/2026) : le total et chaque pôle sont toujours montrés, quel que
# soit le nombre de personnes ; la masse salariale ne va qu'à la direction, à la finance et aux
# fondateurs (`policies.role_rights`). Seules les personnes sans pôle forment « Autres pôles ».
MASS_MINIMUM = 1


@dataclass(frozen=True)
class MassGroup:
    """Un pôle détaillé (`department_id`), ou « Autres pôles » (`department_id` None)."""

    department_id: uuid.UUID | None
    headcount: int
    total_xaf: Decimal


@dataclass(frozen=True)
class Mass:
    headcount: int
    # None quand personne n'est sous contrat ce mois-ci.
    total_xaf: Decimal | None
    departments: tuple[MassGroup, ...]
    others: MassGroup | None


def payroll_mass(
    salaries: list[tuple[uuid.UUID | None, Decimal]], minimum: int = MASS_MINIMUM
) -> Mass:
    """Total et par pôle, sans qu'aucun groupe montré ne compte moins de `minimum` personnes.

    `salaries` : (pôle ou None, salaire de base) de chaque personne sous contrat ce mois-ci.
    Les personnes sans pôle et les petits pôles vont dans « Autres pôles » ; si ce groupe ne
    compte qu'une personne, le plus petit pôle détaillé le rejoint, jusqu'à ce qu'il en compte
    assez ou qu'il ne reste rien à détailler.
    """
    groups: dict[uuid.UUID, list[Decimal]] = {}
    others: list[Decimal] = []
    for department, salary in salaries:
        if department is None:
            others.append(salary)
        else:
            groups.setdefault(department, []).append(salary)
    for department in [d for d, rows in groups.items() if len(rows) < minimum]:
        others.extend(groups.pop(department))
    while others and len(others) < minimum and groups:
        smallest = min(groups, key=lambda d: (len(groups[d]), sum(groups[d]), str(d)))
        others.extend(groups.pop(smallest))
    headcount = len(salaries)
    if headcount < minimum:
        return Mass(headcount, None, (), None)
    detailed = tuple(
        MassGroup(d, len(rows), sum(rows, Decimal(0)))
        for d, rows in sorted(groups.items(), key=lambda item: -sum(item[1]))
    )
    rest = MassGroup(None, len(others), sum(others, Decimal(0))) if others else None
    return Mass(headcount, sum((s for _, s in salaries), Decimal(0)), detailed, rest)


# --- Dépôt groupé : à qui va chaque fichier (#170) ---


def _words(value: str) -> set[str]:
    """Mots sans accents ni casse : « Fiche_Ondo-Mézui 12.pdf » → {fiche, ondo, mezui, 12, pdf}."""
    plain = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    return {w for w in re.split(r"[^a-z0-9]+", plain) if w}


@dataclass(frozen=True)
class Person:
    user_id: uuid.UUID
    given_name: str
    family_name: str
    reference: str


def match_payslip(filename: str, people: list[Person]) -> uuid.UUID | None:
    """La personne d'un fichier de fiche : sa référence de paie (« E-1A2B3C4D »), sinon son
    prénom et son nom. Rien si personne ou plusieurs personnes correspondent : la finance
    choisit, Jini ne devine jamais."""
    words = _words(filename)
    by_reference = [p for p in people if _words(p.reference) <= words]
    if by_reference:
        return by_reference[0].user_id if len(by_reference) == 1 else None
    by_name = [
        p
        for p in people
        if _words(p.family_name)
        and _words(p.given_name)
        and _words(p.family_name) <= words
        and _words(p.given_name) <= words
    ]
    return by_name[0].user_id if len(by_name) == 1 else None
