"""Paie (SPEC §6.J, RG-25 à RG-27) : contrôles avant de créer les fiches.

Jini ne calcule ni cotisation ni impôt. Il vérifie seulement que les montants du comptable se
tiennent : la bonne période, des personnes connues, rien qui manque, et net = brut - retenues.
Interface pure ; tests/test_policies_payroll.py en est la spécification.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

CONTRACT_TYPES = ("permanent", "fixed_term", "internship", "other")
ITEM_KINDS = ("bonus", "overtime", "absence", "leave", "advance")
# Unité de saisie de chaque élément : XAF, heures ou jours.
UNITS = {"bonus": "xaf", "advance": "xaf", "overtime": "hours", "absence": "days", "leave": "days"}
MAX_LINES = 30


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
        problems = [f"Montant illisible : {label}" for label in row.unreadable]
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
            problems.append(f"Il manque : {', '.join(missing)}")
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
