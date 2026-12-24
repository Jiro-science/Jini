"""Lecture robuste d'un classeur Excel réel (demande du porteur, 17 novembre 2026).

Ce module trouve et lit les tableaux, sans leur donner de sens métier ; le rangement dans le
registre se décide ailleurs, après validation du porteur. Il tient face à un classeur tenu à la
main :
- toutes les feuilles sont lues ; un tableau peut commencer n'importe où (ligne 7, colonne E) et
  une feuille peut en contenir plusieurs (cofondateurs, puis investisseurs) ;
- l'en-tête est reconnu par ses mots (sans accent ni casse) ; un en-tête sur deux lignes (mois
  fusionné au-dessus de « MA », « MS », « DETTE ») donne des colonnes « novembre / ma » ;
- les montants « 2,386,000 FCFA », « 2 386 000 », « 1.500.000 », « - », « 0 FCFA », « (500) »
  sont compris ; ce qui reste illisible est signalé, jamais deviné ;
- la ligne TOTAL n'est pas une ligne de données : elle sert à contrôler la somme des lignes.
Limites : 50 feuilles, 2 000 lignes par tableau (au-delà, un problème est signalé).
"""

import io
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from openpyxl import load_workbook

MAX_SHEETS = 50
MAX_ROWS = 2000
# Unités et devises tolérées dans une cellule de montant.
_CURRENCY = re.compile(r"(f\s*cfa|fcfa|xaf|eur|€|cfa)", re.IGNORECASE)
_SPACES = re.compile(r"[\s" + chr(0xA0) + chr(0x202F) + "']")  # espaces, insécables, apostrophe


def normalize(value: object) -> str:
    """Forme comparable d'un libellé : minuscules, sans accent ni ponctuation."""
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return " ".join("".join(c if c.isalnum() else " " for c in text.lower()).split())


def parse_amount(value: object) -> Decimal | None:
    """Montant lu tel qu'il est écrit ; None si vide ; ValueError si illisible."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("valeur logique")
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    text = _SPACES.sub("", _CURRENCY.sub("", str(value))).strip()
    if text == "":
        return None
    if text in ("-", chr(0x2013), chr(0x2014)):  # tiret, tiret moyen, tiret long
        return Decimal(0)
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    if text.startswith("-"):
        negative, text = True, text[1:]
    if not re.fullmatch(r"[0-9.,]+", text):
        raise ValueError("montant illisible")
    text = _separators(text)
    try:
        amount = Decimal(text)
    except InvalidOperation as error:
        raise ValueError("montant illisible") from error
    return -amount if negative else amount


def _separators(text: str) -> str:
    """Retire les séparateurs de milliers et garde le séparateur décimal.

    - « , » et « . » présents : le dernier des deux est décimal (« 1.234,50 », « 1,234.50 ») ;
    - un seul signe, plusieurs fois : milliers, groupes de trois chiffres (« 2,386,000 ») ;
    - un seul signe, une fois : milliers s'il est suivi de trois chiffres (« 1,500 » = 1500,
      montants en XAF), décimal sinon (« 58,52 »).
    """
    if "," in text and "." in text:
        decimal_mark = "," if text.rfind(",") > text.rfind(".") else "."
        thousands = "." if decimal_mark == "," else ","
        whole, _, decimals = text.replace(thousands, "").partition(decimal_mark)
        return f"{whole}.{decimals}"
    for mark in (",", "."):
        if mark not in text:
            continue
        head, *groups = text.split(mark)
        if len(groups) == 1 and len(groups[0]) != 3:
            return f"{head}.{groups[0]}"
        if 1 <= len(head) <= 3 and all(len(g) == 3 for g in groups):
            return head + "".join(groups)
        raise ValueError("séparateurs incohérents")
    return text


@dataclass
class Table:
    sheet: str
    # Ligne de l'en-tête dans la feuille (1 = première ligne).
    header_row: int
    # Libellés normalisés des colonnes, dans l'ordre ; « mois / ma » pour un en-tête double.
    columns: list[str]
    # Lignes de données : numéro de ligne Excel et valeurs brutes par libellé.
    rows: list[tuple[int, dict[str, object]]] = field(default_factory=list)
    total: dict[str, object] | None = None
    problems: list[str] = field(default_factory=list)

    def check_totals(self, amount_columns: list[str]) -> list[str]:
        """Compare la somme des lignes à la ligne TOTAL du fichier, colonne par colonne."""
        if self.total is None:
            return []
        found = []
        for column in amount_columns:
            try:
                expected = parse_amount(self.total.get(column))
                values = [parse_amount(values.get(column)) for _, values in self.rows]
            except ValueError:
                continue
            if expected is None:
                continue
            computed = sum((v for v in values if v is not None), Decimal(0))
            if computed != expected:
                found.append(
                    f"{self.sheet} : la somme de « {column} » ({computed}) ne correspond pas "
                    f"au total du fichier ({expected})"
                )
        return found


def _is_header(cells: list[object], keywords: set[str]) -> bool:
    """Au moins deux libellés reconnus. Un mot court (« ma », « ms ») doit être le libellé
    entier : sinon un prénom qui le contient ferait d'une ligne de données un en-tête."""
    labels = {normalize(c) for c in cells if c not in (None, "")}
    hits = sum(
        1 for label in labels if any(k == label or (len(k) > 3 and k in label) for k in keywords)
    )
    return hits >= 2


def _labels(above: list[object], header: list[object]) -> list[str]:
    """Libellés des colonnes. Une ligne de groupe au-dessus (au moins deux libellés, cellules
    fusionnées lues sur leur première case) préfixe ses colonnes : « novembre / ma ». Un tableau
    mensuel (colonnes MA et MS) accepte un seul mois au-dessus ; ailleurs, un libellé seul au-dessus
    reste un titre de feuille, jamais un groupe."""
    groups = sum(1 for c in above if normalize(c))
    monthly = {"ma", "ms"} <= {normalize(c) for c in header}
    use_groups = groups >= 2 or (monthly and groups == 1)
    labels: list[str] = []
    group = ""
    for index, cell in enumerate(header):
        if use_groups and index < len(above) and normalize(above[index]):
            group = normalize(above[index])
        label = normalize(cell)
        labels.append(f"{group} / {label}" if use_groups and group and label else label)
    return labels


def read_tables(data: bytes, keywords: set[str]) -> tuple[list[Table], list[str]]:
    """Tous les tableaux du classeur dont l'en-tête contient au moins deux mots de `keywords`."""
    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    tables: list[Table] = []
    problems: list[str] = []
    try:
        if len(workbook.worksheets) > MAX_SHEETS:
            problems.append(f"Plus de {MAX_SHEETS} feuilles : seules les premières sont lues")
        for sheet in workbook.worksheets[:MAX_SHEETS]:
            grid: list[list[object]] = [list(row) for row in sheet.iter_rows(values_only=True)]
            tables += _tables_of(sheet.title, grid, keywords)
    finally:
        workbook.close()
    return tables, problems


def _tables_of(name: str, grid: list[list[object]], keywords: set[str]) -> list[Table]:
    tables: list[Table] = []
    index = 0
    while index < len(grid):
        row = grid[index]
        if not _is_header(row, keywords):
            index += 1
            continue
        start = next((i for i, c in enumerate(row) if c not in (None, "")), 0)
        above = grid[index - 1][start:] if index > 0 else []
        table = Table(sheet=name, header_row=index + 1, columns=_labels(above, row[start:]))
        index += 1
        while index < len(grid):
            cells = grid[index][start:]
            if all(c in (None, "") for c in cells) or _is_header(cells, keywords):
                break
            values = dict(zip(table.columns, cells, strict=False))
            first = normalize(cells[0] if cells else "")
            if first.startswith("total"):
                table.total = values
            elif len(table.rows) >= MAX_ROWS:
                table.problems.append(f"{name} : plus de {MAX_ROWS} lignes, tableau tronqué")
                break
            else:
                table.rows.append((index + 1, values))
            index += 1
        tables.append(table)
    return tables
