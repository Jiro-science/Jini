"""Aperçu du classeur réel « COMPTA », feuille par feuille (réponses du porteur, 17 novembre 2026).

Chaque tableau trouvé par `workbook.read_tables` reçoit une nature d'après ses colonnes, ses
montants lus et ses contrôles (sommes, dettes). Rien n'est écrit : le rangement attend, pour
chaque nature, la réponse ou le module qui manque (`status`) :
- apports au capital (COFONDATEUR, MONTANT A APPORTER, MONTANT APPORTE, DETTE) : la valeur d'une
  action est inconnue, donc aucun nombre d'actions ne peut être inscrit au registre ;
- charges fixes (par mois : MA, MS, DETTE) : nature des versements à confirmer (« je crois un
  don ») ;
- investissement application (PHASE 1 à 3, SOMME TOTALE, ACTIONS en pourcentage) : ce sont des
  promesses ; le nombre d'actions promises viendra de l'apport divisé par le prix de chaque phase,
  jamais du pourcentage, et rien n'entre au registre avant une augmentation de capital ;
- dette de l'entreprise (BAILLEURS, DETTE, INTERET MENSUEL…) : prêts, module à venir ;
- tout autre tableau est ignoré.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from jini.capital.workbook import Table, normalize, parse_amount, read_tables

# Mots qui signalent un en-tête dans ce classeur (sans accent ni casse).
KEYWORDS = {
    "cofondateur",
    "confondateur",  # faute de frappe présente dans le classeur réel
    "investisseur",
    "bailleur",
    "montant",
    "apporter",
    "apporte",
    "application",
    "phase",
    "somme",
    "actions",
    "dette",
    "interet",
    "statut",
    "ma",
    "ms",
}
MAX_LABEL = 200


class Kind(StrEnum):
    CAPITAL_CONTRIBUTIONS = "capital_contributions"
    FIXED_CHARGES = "fixed_charges"
    INVESTMENT_PROMISES = "investment_promises"
    COMPANY_LOANS = "company_loans"
    OTHER = "other"


class Status(StrEnum):
    """Ce qui manque avant de ranger la nature au registre (rien n'est importé d'ici là)."""

    AWAITING_SHARE_VALUE = "awaiting_share_value"
    AWAITING_NATURE = "awaiting_nature"
    PROMISES_AWAITING_PRICES = "promises_awaiting_prices"
    LOANS_MODULE_PENDING = "loans_module_pending"
    IGNORED = "ignored"


STATUS_OF = {
    Kind.CAPITAL_CONTRIBUTIONS: Status.AWAITING_SHARE_VALUE,
    Kind.FIXED_CHARGES: Status.AWAITING_NATURE,
    Kind.INVESTMENT_PROMISES: Status.PROMISES_AWAITING_PRICES,
    Kind.COMPANY_LOANS: Status.LOANS_MODULE_PENDING,
    Kind.OTHER: Status.IGNORED,
}


@dataclass
class PreviewLine:
    line: int
    label: str
    # Nom reconnu parmi les actionnaires de Jini (nom et prénom, dans un sens ou dans l'autre).
    known: bool
    amounts: dict[str, Decimal | None]
    texts: dict[str, str]
    problems: list[str] = field(default_factory=list)


@dataclass
class PreviewTable:
    sheet: str
    header_row: int
    kind: Kind
    status: Status
    columns: list[str]
    lines: list[PreviewLine]
    problems: list[str]


def kind_of(columns: list[str]) -> Kind:
    joined = " | ".join(columns)
    if any(c.endswith(" / ma") for c in columns) and any(c.endswith(" / ms") for c in columns):
        return Kind.FIXED_CHARGES
    if "phase" in joined:
        return Kind.INVESTMENT_PROMISES
    if "bailleur" in joined or "interet" in joined:
        return Kind.COMPANY_LOANS
    if "a apporter" in joined and any(c.endswith("apporte") for c in columns):
        return Kind.CAPITAL_CONTRIBUTIONS
    return Kind.OTHER


def _number(value: object) -> Decimal | None:
    """Montant, ou pourcentage « 58,52 % » (ACTIONS, INTERET MENSUEL) lu comme 58.52."""
    if isinstance(value, str) and value.strip().endswith("%"):
        value = value.strip()[:-1]
    return parse_amount(value)


def _text_column(column: str) -> bool:
    return "statut" in column


def _debt_mismatch(due: Decimal | None, paid: Decimal | None, debt: Decimal | None) -> bool:
    """Dette écrite différente de « dû moins versé » (un trop-versé donne une dette nulle)."""
    if due is None or paid is None or debt is None:
        return False
    return debt != max(due - paid, Decimal(0))


def _checks(kind: Kind, amounts: dict[str, Decimal | None]) -> list[str]:
    """Contrôles de cohérence d'une ligne ; un écart est montré, jamais corrigé."""

    def get(*words: str) -> Decimal | None:
        for column, amount in amounts.items():
            if all(w in column for w in words):
                return amount
        return None

    found: list[str] = []
    if kind is Kind.CAPITAL_CONTRIBUTIONS:
        # « apporter » contient « apporte » : la colonne versée se reconnaît par sa fin.
        paid = next((a for c, a in amounts.items() if c.endswith("apporte")), None)
        due, debt = get("a apporter"), get("dette")
        if _debt_mismatch(due, paid, debt):
            found.append("dette différente de « à apporter » moins « apporté »")
    elif kind is Kind.FIXED_CHARGES:
        months = {c.rsplit(" / ", 1)[0] for c in amounts if " / " in c}
        for month in sorted(months):
            due, paid = amounts.get(f"{month} / ma"), amounts.get(f"{month} / ms")
            debt = amounts.get(f"{month} / dette")
            if _debt_mismatch(due, paid, debt):
                found.append(f"{month} : dette différente de MA moins MS")
    elif kind is Kind.INVESTMENT_PROMISES:
        phases = [a for c, a in amounts.items() if "phase" in c and a is not None]
        total = get("somme")
        if total is not None and phases and sum(phases, Decimal(0)) != total:
            found.append("somme totale différente de la somme des phases")
    return found


def _line(
    kind: Kind, line: int, values: dict[str, object], columns: list[str], keys: set[str]
) -> PreviewLine:
    label = str(values.get(columns[0]) or "").strip()[:MAX_LABEL]
    amounts: dict[str, Decimal | None] = {}
    texts: dict[str, str] = {}
    problems: list[str] = []
    for column in columns[1:]:
        if not column:
            continue
        raw = values.get(column)
        if _text_column(column):
            texts[column] = str(raw or "").strip()[:MAX_LABEL]
            continue
        try:
            amounts[column] = _number(raw)
        except ValueError:
            amounts[column] = None
            problems.append(f"« {column} » illisible")
    if not label:
        problems.append("nom absent")
    problems += _checks(kind, amounts)
    return PreviewLine(
        line=line,
        label=label,
        known=normalize(label) in keys,
        amounts=amounts,
        texts=texts,
        problems=problems,
    )


def _table(table: Table, keys: set[str]) -> PreviewTable:
    kind = kind_of(table.columns)
    lines = (
        []
        if kind is Kind.OTHER
        else [_line(kind, number, values, table.columns, keys) for number, values in table.rows]
    )
    amount_columns = [c for c in table.columns[1:] if c and not _text_column(c)]
    problems = [*table.problems]
    if kind is not Kind.OTHER:
        problems += table.check_totals(amount_columns)
    return PreviewTable(
        sheet=table.sheet,
        header_row=table.header_row,
        kind=kind,
        status=STATUS_OF[kind],
        columns=table.columns,
        lines=lines,
        problems=problems,
    )


def preview_workbook(
    data: bytes, shareholder_keys: set[str]
) -> tuple[list[PreviewTable], list[str]]:
    """Lecture du classeur et contrôles, sans aucune écriture."""
    tables, problems = read_tables(data, KEYWORDS)
    return [_table(t, shareholder_keys) for t in tables], problems
