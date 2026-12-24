"""Import de l'Excel du registre existant (SPEC §6.B, D20, #88).

Lecture seule de la première feuille (openpyxl, XML durci par defusedxml), colonnes reconnues par
leur en-tête (synonymes ci-dessous, sans tenir compte des accents ni de la casse). Chaque ligne est
convertie en mouvement à proposer, avec la liste de ses problèmes (associé inconnu, montant
manquant…). Rien n'est enregistré ici : les lignes retenues deviennent des mouvements PROPOSÉS qui
suivent le circuit 5.2, puis chaque associé vérifie ses lignes.
"""

import io
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from openpyxl import load_workbook

from jini.policies.capital import may_amount, may_date

MAX_ROWS = 2000
NBSP = chr(0xA0)

# Champ → en-têtes acceptés (forme normalisée : minuscules, sans accent ni ponctuation).
HEADERS: dict[str, tuple[str, ...]] = {
    "shareholder": ("actionnaire", "associe", "beneficiaire", "acquereur", "nom"),
    "seller": ("cedant", "vendeur"),
    "type": ("type", "nature", "operation", "mouvement"),
    "occurred_on": ("date", "date operation", "date du mouvement"),
    "shares": ("nombre d actions", "actions", "nb actions", "nombre"),
    "unit_price": ("prix unitaire", "prix", "prix par action"),
    "amount": ("montant", "montant total", "somme"),
    "currency": ("devise", "monnaie"),
    "due_date": ("echeance", "echeance de liberation", "date limite"),
    "rationale": ("pourquoi", "commentaire", "motif", "libelle", "observations"),
}
TYPES: dict[str, str] = {
    "souscription": "subscription",
    "liberation": "capital_payment",
    "cession": "share_transfer",
    "apport en numeraire": "cash_contribution",
    "apport numeraire": "cash_contribution",
    "apport en nature": "in_kind_contribution",
    "apport nature": "in_kind_contribution",
}


def normalize(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return " ".join("".join(c if c.isalnum() else " " for c in text.lower()).split())


@dataclass
class ImportRow:
    line: int
    values: dict[str, Any] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def _decimal(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return Decimal(str(value))
    text = str(value).replace(NBSP, "").replace(" ", "").replace("XAF", "").replace("€", "")
    text = text.replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _columns(header: tuple[object, ...]) -> dict[str, int]:
    found: dict[str, int] = {}
    for index, cell in enumerate(header):
        name = normalize(cell)
        for fieldname, aliases in HEADERS.items():
            if name in aliases and fieldname not in found:
                found[fieldname] = index
    return found


def parse(
    data: bytes, shareholders: dict[str, uuid.UUID], today: date
) -> tuple[list[ImportRow], list[str]]:
    """Lignes à proposer et problèmes du fichier. `shareholders` : nom ou adresse normalisés →
    identifiant d'associé (« prénom nom », « nom prénom » et adresse)."""
    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        sheet = workbook.worksheets[0]
        rows = sheet.iter_rows(values_only=True)
        header = next(rows, None)
        if header is None:
            return [], ["Feuille vide"]
        columns = _columns(header)
        missing = [f for f in ("shareholder", "type", "occurred_on", "amount") if f not in columns]
        if missing:
            labels = {f: HEADERS[f][0] for f in missing}
            return [], [f"Colonnes introuvables : {', '.join(labels.values())}"]
        result: list[ImportRow] = []
        for number, raw in enumerate(rows, start=2):
            if all(cell in (None, "") for cell in raw):
                continue
            if len(result) >= MAX_ROWS:
                return result, [f"Plus de {MAX_ROWS} lignes : fichier tronqué"]
            result.append(_row(number, raw, columns, shareholders, today))
        return result, []
    finally:
        workbook.close()


def _cell(raw: tuple[object, ...], columns: dict[str, int], name: str) -> object:
    index = columns.get(name)
    return raw[index] if index is not None and index < len(raw) else None


def _row(
    number: int,
    raw: tuple[object, ...],
    columns: dict[str, int],
    shareholders: dict[str, uuid.UUID],
    today: date,
) -> ImportRow:
    row = ImportRow(line=number)

    def get(name: str) -> object:
        return _cell(raw, columns, name)

    owner = shareholders.get(normalize(get("shareholder")))
    if owner is None:
        row.problems.append("Associé inconnu")
    kind = TYPES.get(normalize(get("type")))
    if kind is None:
        row.problems.append("Type de mouvement inconnu")
    occurred = _date(get("occurred_on"))
    if occurred is None:
        row.problems.append("Date manquante ou illisible")
    elif not (dated := may_date(occurred, today)).allowed:
        row.problems.append(dated.reason or "Date refusée")
    amount = _decimal(get("amount"))
    if amount is None or amount < 0:
        row.problems.append("Montant manquant ou illisible")
    shares_value = _decimal(get("shares"))
    shares = int(shares_value) if shares_value is not None else 0
    if kind not in (None, "capital_payment") and shares <= 0:
        row.problems.append("Nombre d'actions manquant")
    price = _decimal(get("unit_price")) or None
    if kind is not None and amount is not None:
        priced = may_amount(kind, shares, price, amount)
        if not priced.allowed:
            row.problems.append(priced.reason or "Montant refusé")
    seller = None
    if kind == "share_transfer":
        seller = shareholders.get(normalize(get("seller")))
        if seller is None:
            row.problems.append("Cédant inconnu")
    raw_currency = str(get("currency") or "")
    # « € » disparaît à la normalisation : le reconnaître avant.
    currency = "EUR" if "€" in raw_currency else (normalize(raw_currency).upper() or "XAF")
    if currency in ("EURO", "EUROS", "E"):
        currency = "EUR"
    if currency not in ("XAF", "EUR"):
        row.problems.append("Devise inconnue (XAF ou EUR)")
    rationale = str(get("rationale") or "").strip() or "Import du registre existant"
    row.values = {
        "type": kind,
        "shareholder_id": str(owner) if owner else None,
        "from_shareholder_id": str(seller) if seller else None,
        "shares": 0 if kind == "capital_payment" else shares,
        "unit_price": str(price) if price is not None else None,
        "currency": currency,
        "amount_original": str(amount) if amount is not None else None,
        "due_date": (
            d.isoformat() if (d := _date(get("due_date"))) and kind == "subscription" else None
        ),
        "occurred_on": occurred.isoformat() if occurred else None,
        "rationale": rationale[:500],
    }
    return row
