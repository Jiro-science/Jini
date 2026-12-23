"""Import de l'Excel du registre (#88) : en-têtes, conversions, problèmes ligne par ligne."""

import io
import uuid
from datetime import date, datetime

from openpyxl import Workbook

from jini.capital.importer import normalize, parse

TODAY = date(2026, 12, 23)
AWA, BILAL = uuid.uuid4(), uuid.uuid4()
KEYS = {normalize("Awa Exemple"): AWA, normalize("bilal@example.org"): BILAL}


def xlsx(rows: list[list[object]]) -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


HEADER = [
    "Associé",
    "Opération",
    "Date",
    "Nombre d'actions",
    "Prix unitaire",
    "Montant",
    "Devise",
    "Échéance",
    "Commentaire",
]


def test_rows_are_read_with_header_synonyms() -> None:
    data = xlsx(
        [
            HEADER,
            [
                "awa EXEMPLE",
                "Souscription",
                datetime(2024, 3, 1),
                100,
                10000,
                "1 000 000",
                "XAF",
                "31/12/2026",
                "Tour fondateur",
            ],
            [
                "bilal@example.org",
                "Apport en numéraire",
                "15/06/2025",
                50,
                None,
                655.96,
                "€",
                None,
                None,
            ],
        ]
    )
    rows, problems = parse(data, KEYS, TODAY)
    assert problems == []
    first, second = rows
    assert first.problems == [] and first.line == 2
    assert first.values["shareholder_id"] == str(AWA)
    assert first.values["type"] == "subscription" and first.values["shares"] == 100
    assert first.values["amount_original"] == "1000000" and first.values["due_date"] == "2026-12-31"
    assert second.values["currency"] == "EUR" and second.values["type"] == "cash_contribution"
    assert second.values["rationale"] == "Import du registre existant"


def test_problems_are_reported_per_line() -> None:
    data = xlsx(
        [
            HEADER,
            ["Inconnu", "Souscription", "2024-01-01", 10, 1, 10, "XAF", None, None],
            ["Awa Exemple", "Don", "pas une date", None, None, None, "USD", None, None],
        ]
    )
    rows, _ = parse(data, KEYS, TODAY)
    assert rows[0].problems == ["Associé inconnu"]
    assert set(rows[1].problems) == {
        "Type de mouvement inconnu",
        "Date manquante ou illisible",
        "Montant manquant ou illisible",
        "Devise inconnue (XAF ou EUR)",
    }


def test_missing_columns_are_reported() -> None:
    rows, problems = parse(xlsx([["Nom", "Date"], ["Awa Exemple", "2024-01-01"]]), KEYS, TODAY)
    assert rows == [] and problems and "Colonnes introuvables" in problems[0]


def test_transfer_needs_a_known_seller() -> None:
    header = [*HEADER, "Cédant"]
    data = xlsx(
        [header, ["Awa Exemple", "Cession", "2025-01-01", 5, 1, 5, "XAF", None, None, "Inconnu"]]
    )
    [row], _ = parse(data, KEYS, TODAY)
    assert row.problems == ["Cédant inconnu"]


def test_a_future_date_and_a_wrong_total_are_reported_on_the_line() -> None:
    row = ["Awa Exemple", "Souscription", "23/12/2026", 10, 10000, 100000, "XAF", None, None]
    data = xlsx(
        [
            HEADER,
            row,
            [*row[:2], "24/12/2026", *row[3:]],
            [*row[:5], 99999, *row[6:]],
            [*row[:4], None, 99999, *row[6:]],
        ]
    )
    rows, _ = parse(data, KEYS, TODAY)
    assert [len(r.problems) for r in rows] == [0, 1, 1, 0]
