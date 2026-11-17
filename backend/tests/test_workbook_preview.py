"""Aperçu du classeur réel feuille par feuille : natures, contrôles, rien d'importé."""

import io
from decimal import Decimal

from openpyxl import Workbook, load_workbook
from test_workbook import _workbook

from jini.capital.workbook_preview import Kind, Status, kind_of, preview_workbook


def _full_workbook() -> bytes:
    """Le faux classeur de test_workbook, plus une feuille de prêts et une feuille sans intérêt."""
    book = load_workbook(io.BytesIO(_workbook()))
    loans = book.create_sheet("Feuil4")
    rows = [
        ["BAILLEURS", "DETTE", "INTERET MENSUEL", "DETTE A REMBOURSER", "STATUT"],
        ["Eve Supposée", "1,000,000 FCFA", "5 %", "1,050,000 FCFA", "En cours"],
        ["Fred Hypothèse", "douze", "0", "0", "Remboursé"],
    ]
    for row, values in enumerate(rows, start=5):
        for column, value in enumerate(values, start=3):
            loans.cell(row=row, column=column, value=value)
    other = book.create_sheet("Feuil5")
    other["A1"], other["B1"] = "Notes", "Divers"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _tables() -> dict[tuple[str, int], object]:
    tables, problems = preview_workbook(_full_workbook(), {"awa exemple"})
    assert problems == []
    return {(t.sheet, t.header_row): t for t in tables}


def test_each_sheet_gets_its_nature_and_what_it_awaits() -> None:
    tables, _ = preview_workbook(_full_workbook(), set())
    assert [(t.sheet, t.kind, t.status) for t in tables] == [
        ("Feuil1", Kind.CAPITAL_CONTRIBUTIONS, Status.AWAITING_SHARE_VALUE),
        ("Feuil2", Kind.FIXED_CHARGES, Status.AWAITING_NATURE),
        ("Feuil3", Kind.INVESTMENT_PROMISES, Status.PROMISES_AWAITING_PRICES),
        ("Feuil3", Kind.INVESTMENT_PROMISES, Status.PROMISES_AWAITING_PRICES),
        ("Feuil4", Kind.COMPANY_LOANS, Status.LOANS_MODULE_PENDING),
    ]


def test_capital_lines_are_read_and_checked() -> None:
    capital = _tables()[("Feuil1", 7)]
    awa, bilal = capital.lines  # type: ignore[attr-defined]
    assert awa.label == "Awa Exemple" and awa.known and not bilal.known
    assert awa.amounts == {
        "montant a apporter": Decimal(438000),
        "montant apporte": Decimal(632000),
        "dette": Decimal(0),
    }
    assert awa.problems == [] and bilal.problems == []


def test_a_wrong_debt_is_shown_not_fixed() -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["COFONDATEUR", "MONTANT A APPORTER", "MONTANT APPORTE", "DETTE"])
    sheet.append(["Gil Inventé", 500000, 100000, 300000])
    out = io.BytesIO()
    book.save(out)
    (table,), _ = preview_workbook(out.getvalue(), set())
    assert table.lines[0].problems == ["dette différente de « à apporter » moins « apporté »"]
    assert table.lines[0].amounts["dette"] == Decimal(300000)


def test_monthly_charges_are_checked_month_by_month() -> None:
    charges = _tables()[("Feuil2", 13)]
    assert [line.problems for line in charges.lines] == [[], []]  # type: ignore[attr-defined]
    assert charges.problems == []  # type: ignore[attr-defined]


def test_promises_report_the_wrong_total_of_the_file() -> None:
    investors = _tables()[("Feuil3", 20)]
    assert len(investors.problems) == 1  # type: ignore[attr-defined]
    assert "somme totale" in investors.problems[0]  # type: ignore[attr-defined]


def test_loans_keep_status_as_text_and_flag_unreadable_amounts() -> None:
    loans = _tables()[("Feuil4", 5)]
    eve, fred = loans.lines  # type: ignore[attr-defined]
    assert eve.amounts["interet mensuel"] == Decimal(5)
    assert eve.texts == {"statut": "En cours"}
    assert fred.problems == ["« dette » illisible"]


def test_a_first_name_containing_ma_is_not_a_header() -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["COFONDATEUR", "MONTANT A APPORTER", "MONTANT APPORTE", "DETTE"])
    sheet.append(["Thomas Inventé", "Mamy", 0, 0])  # « ma » dans deux libellés
    out = io.BytesIO()
    book.save(out)
    (table,), _ = preview_workbook(out.getvalue(), set())
    assert [line.label for line in table.lines] == ["Thomas Inventé"]


def test_unknown_tables_are_not_interpreted() -> None:
    assert kind_of(["notes", "divers"]) is Kind.OTHER
    assert kind_of(["cofondateur", "dette"]) is Kind.OTHER
