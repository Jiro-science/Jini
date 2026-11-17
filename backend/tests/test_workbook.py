"""Lecture robuste d'un classeur réel : faux classeur de même structure, noms inventés."""

import io
from decimal import Decimal

import pytest
from openpyxl import Workbook

from jini.capital.workbook import normalize, parse_amount, read_tables

KEYWORDS = {"cofondateur", "investisseur", "montant", "application", "actions", "ma", "ms"}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2,386,000 FCFA", Decimal(2386000)),
        ("0 FCFA", Decimal(0)),
        ("1 500 000", Decimal(1500000)),
        ("1" + chr(0xA0) + "500" + chr(0x202F) + "000 XAF", Decimal(1500000)),
        ("1.500.000", Decimal(1500000)),
        ("1,500", Decimal(1500)),  # trois chiffres après le signe : milliers
        ("58,52", Decimal("58.52")),
        ("58.52", Decimal("58.52")),
        ("1.234,50", Decimal("1234.50")),
        ("1,234.50", Decimal("1234.50")),
        ("-", Decimal(0)),
        ("(500)", Decimal(-500)),
        (126.481, Decimal("126.481")),
        (438000, Decimal(438000)),
        ("", None),
        (None, None),
    ],
)
def test_amounts(raw: object, expected: Decimal | None) -> None:
    assert parse_amount(raw) == expected


@pytest.mark.parametrize("raw", ["douze mille", "1,23,456", "12..5", True])
def test_unreadable_amounts_are_refused(raw: object) -> None:
    with pytest.raises(ValueError):
        parse_amount(raw)


def _workbook() -> bytes:
    book = Workbook()
    capital = book.active
    assert capital is not None
    capital.title = "Feuil1"
    capital["H4"] = "CAPITAL SOCIAL"
    capital.append([])
    for row, values in enumerate(
        [
            ["COFONDATEUR", "MONTANT A APPORTER", "MONTANT APPORTE", "DETTE"],
            ["Awa Exemple", "438,000 FCFA", "632,000 FCFA", "-"],
            ["Bilal Fictif", "292,000 FCFA", "0 FCFA", "292,000"],
        ],
        start=7,
    ):
        for column, value in enumerate(values, start=7):  # colonne G
            capital.cell(row=row, column=column, value=value)

    charges = book.create_sheet("Feuil2")
    charges["I12"], charges["L12"] = "NOVEMBRE", "DECEMBRE"
    header = ["CONFONDATEURS", "MA", "MS", "DETTE", "MA", "MS", "DETTE"]
    lines = [
        header,
        ["Awa Exemple", 144150, 144150, 0, 96600, 96600, 0],
        ["Bilal Fictif", 96100, 0, 96100, 41400, 41400, 0],
        ["TOTAL", 240250, 144150, 96100, 138000, 138000, 0],
    ]
    for row, values in enumerate(lines, start=13):
        for column, value in enumerate(values, start=8):  # colonne H
            charges.cell(row=row, column=column, value=value)

    investments = book.create_sheet("Feuil3")
    investments["F3"] = "INVESTISSEMENT APPLICATION"
    blocks = [
        (
            8,
            ["COFONDATEURS", "APPLICATION PHASE 1", "APPLICATION PHASE 2", "SOMME TOTALE"],
            [["Awa Exemple", "540,000 FCFA", "2,386,000 FCFA", "2,926,000 FCFA"]],
            ["TOTAL", "540,000 FCFA", "2,386,000 FCFA", "2,926,000 FCFA"],
        ),
        (
            20,
            ["INVESTISSEURS", "APPLICATION PHASE 1", "APPLICATION PHASE 2", "SOMME TOTALE"],
            [
                ["Carla Inventée", "500,000 FCFA", "500,000 FCFA", "1,000,000 FCFA"],
                ["Dan Imaginaire", "0 FCFA", "250,000 FCFA", "250,000 FCFA"],
            ],
            # Total faux exprès : la somme des lignes (1 250 000) ne correspond pas.
            ["TOTAL", "500,000 FCFA", "750,000 FCFA", "1,300,000 FCFA"],
        ),
    ]
    for start, head, rows, total in blocks:
        for offset, values in enumerate([head, *rows, total]):
            for column, value in enumerate(values, start=5):  # colonne E
                investments.cell(row=start + offset, column=column, value=value)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_tables_are_found_on_every_sheet_wherever_they_start() -> None:
    tables, problems = read_tables(_workbook(), KEYWORDS)
    assert problems == []
    assert [(t.sheet, t.header_row) for t in tables] == [
        ("Feuil1", 7),
        ("Feuil2", 13),
        ("Feuil3", 8),
        ("Feuil3", 20),
    ]
    capital = tables[0]
    assert capital.columns == ["cofondateur", "montant a apporter", "montant apporte", "dette"]
    assert [line for line, _ in capital.rows] == [8, 9]
    assert capital.total is None


def test_two_line_headers_combine_month_and_column() -> None:
    charges = read_tables(_workbook(), KEYWORDS)[0][1]
    assert charges.columns == [
        "confondateurs",
        "novembre / ma",
        "novembre / ms",
        "novembre / dette",
        "decembre / ma",
        "decembre / ms",
        "decembre / dette",
    ]
    # La ligne TOTAL n'est pas une donnée ; elle confirme les sommes.
    assert len(charges.rows) == 2
    assert charges.check_totals(["novembre / ma", "novembre / ms", "decembre / ma"]) == []


def test_a_wrong_total_is_reported_not_trusted() -> None:
    investors = read_tables(_workbook(), KEYWORDS)[0][3]
    assert normalize(investors.columns[0]) == "investisseurs"
    problems = investors.check_totals(["application phase 1", "somme totale"])
    assert len(problems) == 1 and "somme totale" in problems[0]


def test_a_sheet_title_above_a_table_is_not_a_column_group() -> None:
    investments = read_tables(_workbook(), KEYWORDS)[0][2]
    assert investments.columns[1] == "application phase 1"


def test_a_single_month_above_a_monthly_table_is_a_group() -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append([None, "NOVEMBRE", None, None])
    sheet.append(["CONFONDATEURS", "MA", "MS", "DETTE"])
    sheet.append(["Awa Exemple", 100, 100, 0])
    out = io.BytesIO()
    book.save(out)
    (table,), _ = read_tables(out.getvalue(), KEYWORDS)
    assert table.columns[1:3] == ["novembre / ma", "novembre / ms"]
