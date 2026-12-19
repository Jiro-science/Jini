"""Classeur type de la paie (SPEC §6.J étapes 2 et 3, ADR-0047).

Le format du comptable n'est pas encore connu (porteur, 19/12/2026) : Jini fournit donc le sien.
Il le remplit avec les personnes, leurs salaires de base et les éléments du mois ; le comptable
complète le brut, les retenues et le net. Toute colonne de montants qu'il ajoute (une cotisation,
une indemnité) est reprise telle quelle sur la fiche. Les colonnes se reconnaissent à leur titre,
dans n'importe quel ordre, avec les noms usuels.
"""

import io
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from jini.capital.workbook import normalize, parse_amount
from jini.policies.payroll import Row

MAX_ROWS = 1000
MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
# Colonnes écrites par Jini, pour information : jamais relues comme montants.
KNOWN = (
    "Référence",
    "Nom",
    "Poste",
    "Pôle",
    "Salaire de base",
    "Primes",
    "Heures supplémentaires",
    "Jours d'absence",
    "Jours de congé",
    "Avances",
)
TO_FILL = ("Salaire brut", "Total des retenues", "Net à payer")
ALIASES = {
    "reference": {"reference", "ref", "matricule"},
    "name": {"nom", "employe", "nom et prenom", "nom complet"},
    "gross": {"salaire brut", "brut", "total brut"},
    "deductions": {"total des retenues", "retenues", "total retenues"},
    "net": {"net a payer", "net", "salaire net"},
}


class WorkbookRefusedError(ValueError):
    """Classeur refusé : le message dit quoi corriger."""


@dataclass(frozen=True)
class Person:
    reference: str
    name: str
    job_title: str
    department: str
    base_salary: Decimal
    items: dict[str, Decimal]


def label(period: date) -> str:
    return f"{MONTHS[period.month - 1]} {period.year}"


def _safe(text: str) -> str:
    """Un texte qui commence comme une formule resterait une formule dans Excel."""
    return f"'{text}" if text[:1] in ("=", "+", "-", "@") else text


def write(period: date, people: list[Person]) -> bytes:
    book = Workbook()
    book.remove(book.worksheets[0])
    sheet = book.create_sheet("Paie")
    sheet["A1"], sheet["B1"] = "Période", f"{period:%Y-%m}"
    sheet["C1"] = f"Paie de {label(period)}. Complétez les colonnes vertes ; ajoutez une colonne "
    sheet["C1"] = f"{sheet['C1'].value}par cotisation ou indemnité si vous le souhaitez."
    bold, green = Font(bold=True), PatternFill("solid", fgColor="D6F0E0")
    for index, title in enumerate((*KNOWN, *TO_FILL), start=1):
        cell = sheet.cell(row=3, column=index, value=title)
        cell.font = bold
        if title in TO_FILL:
            cell.fill = green
        sheet.column_dimensions[get_column_letter(index)].width = max(14, len(title) + 3)
    for number, person in enumerate(people, start=4):
        values = (
            person.reference,
            _safe(person.name),
            _safe(person.job_title),
            _safe(person.department),
            person.base_salary,
            *(
                person.items.get(kind, Decimal(0))
                for kind in ("bonus", "overtime", "absence", "leave", "advance")
            ),
        )
        for index, value in enumerate(values, start=1):
            sheet.cell(row=number, column=index, value=value)
        for index in range(len(KNOWN) + 1, len(KNOWN) + len(TO_FILL) + 1):
            sheet.cell(row=number, column=index).fill = green
        for index in (5, 6, 10, 11, 12, 13):
            sheet.cell(row=number, column=index).number_format = "#,##0"
    sheet.freeze_panes = "C4"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _period(cells: list[object]) -> date | None:
    for value in cells:
        if isinstance(value, date):
            return date(value.year, value.month, 1)
        found = re.search(r"\b(20\d\d)-(0[1-9]|1[0-2])\b", str(value or ""))
        if found:
            return date(int(found[1]), int(found[2]), 1)
    return None


def read(data: bytes) -> tuple[date | None, list[Row]]:
    """Période écrite dans le classeur et lignes du comptable."""
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheet = book.worksheets[0]
        grid: list[list[object]] = [
            list(r) for r in sheet.iter_rows(max_row=MAX_ROWS + 10, max_col=60, values_only=True)
        ]
    except Exception as exc:
        raise WorkbookRefusedError("Ce fichier Excel ne se lit pas.") from exc
    head, columns = None, {}
    for index, cells in enumerate(grid[:15]):
        titles = {normalize(v): i for i, v in reversed(list(enumerate(cells))) if v is not None}
        found = {
            key: next((titles[n] for n in names if n in titles), None)
            for key, names in ALIASES.items()
        }
        if found["reference"] is not None and found["net"] is not None:
            head, columns = index, found
            break
    if head is None:
        raise WorkbookRefusedError(
            "Colonnes introuvables : gardez au moins « Référence », « Salaire brut », "
            "« Total des retenues » et « Net à payer »."
        )
    missing = [
        t
        for t, k in (("Salaire brut", "gross"), ("Total des retenues", "deductions"))
        if columns[k] is None
    ]
    if missing:
        raise WorkbookRefusedError(f"Colonne introuvable : {', '.join(missing)}.")
    used = {i for i in columns.values() if i is not None}
    informative = {normalize(t) for t in KNOWN}
    extra = [
        (i, " ".join(str(v).split())[:60])
        for i, v in enumerate(grid[head])
        if v is not None and i not in used and normalize(v) not in informative
    ]

    def cell(cells: list[object], index: int | None) -> object:
        return cells[index] if index is not None and index < len(cells) else None

    rows = []
    for number, cells in enumerate(grid[head + 1 :], start=head + 2):
        reference = str(cell(cells, columns["reference"]) or "").strip()
        if not reference:
            continue  # ligne vide ou total en bas de tableau
        unreadable: list[str] = []
        amounts: dict[str, Decimal | None] = {}
        for key, title in (("gross", "brut"), ("deductions", "retenues"), ("net", "net")):
            try:
                amounts[key] = parse_amount(cell(cells, columns[key]))
            except ValueError:
                amounts[key] = None
                unreadable.append(title)
        lines = []
        for index, title in extra:
            try:
                amount = parse_amount(cell(cells, index))
            except ValueError:
                continue  # une colonne de commentaires n'est pas un montant
            if amount:
                lines.append((title, amount))
        rows.append(
            Row(
                number,
                reference,
                str(cell(cells, columns["name"]) or "").strip(),
                amounts["gross"],
                amounts["deductions"],
                amounts["net"],
                tuple(lines),
                tuple(unreadable),
            )
        )
    if not rows:
        raise WorkbookRefusedError("Aucune ligne de paie dans ce fichier.")
    if len(rows) > MAX_ROWS:
        raise WorkbookRefusedError(f"{MAX_ROWS} lignes au plus.")
    return _period([v for cells in grid[:head] for v in cells]), rows
