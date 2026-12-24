"""Paie (§6.J) : contrôles du fichier du comptable et aller-retour du classeur type."""

import io
import uuid
from datetime import date
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from jini.payroll import workbook
from jini.policies import payroll as policy
from jini.policies.payroll import Row, check, under_contract


@pytest.mark.parametrize(
    ("month", "allowed"),
    [
        (date(2024, 12, 1), False),
        (date(2025, 1, 1), True),  # création de TaxiPay
        (date(2026, 12, 1), True),
        (date(2027, 12, 1), True),  # douze mois d'avance
        (date(2028, 1, 1), False),
        (date(2099, 1, 1), False),
    ],
)
def test_the_payroll_month_is_bounded(month: date, allowed: bool) -> None:
    today, start = date(2026, 12, 24), date(2025, 1, 1)
    assert policy.may_choose_month(month, today, start).allowed is allowed


ANA, ELI = uuid.uuid4(), uuid.uuid4()
PEOPLE = {"E-1": ANA, "E-2": ELI}


def _row(
    reference: str = "E-1",
    gross: int | None = 500,
    ded: int | None = 80,
    net: int | None = 420,
    **extra: object,
) -> Row:
    def amount(value: int | None) -> Decimal | None:
        return None if value is None else Decimal(value)

    return Row(4, reference, "Ana", amount(gross), amount(ded), amount(net), **extra)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("row", "problem"),
    [
        (_row(), None),
        (_row("E-9"), "inconnue"),
        (_row(net=421), "net ne correspond pas"),
        (_row(ded=None), "manque : retenues"),
        (_row(gross=-500, ded=-920), "négatif"),
        (_row(net=None, unreadable=("net",)), "illisible : net"),
    ],
)
def test_one_row(row: Row, problem: str | None) -> None:
    found = check([row], PEOPLE)[0].problems
    assert (found == ()) if problem is None else any(problem in p for p in found)


def test_the_same_person_twice_is_a_problem() -> None:
    first, second = check([_row(), _row()], PEOPLE)
    assert first.problems == () and "deux fois" in second.problems[0]


@pytest.mark.parametrize(
    ("hired", "ended", "expected"),
    [
        (date(2026, 12, 31), None, True),
        (date(2027, 1, 1), None, False),
        (date(2026, 1, 1), date(2026, 12, 1), True),
        (date(2026, 1, 1), date(2026, 11, 30), False),
    ],
)
def test_who_is_paid_this_month(hired: date, ended: date | None, expected: bool) -> None:
    assert under_contract(hired, ended, date(2026, 12, 1)) is expected


def test_the_accountant_fills_the_workbook_and_adds_a_column() -> None:
    period = date(2026, 12, 1)
    person = workbook.Person(
        "E-1", "=Ana", "Comptable", "Finance", Decimal(400000), {"bonus": Decimal(50000)}
    )
    book = load_workbook(io.BytesIO(workbook.write(period, [person])))
    sheet = book["Paie"]
    assert sheet["B4"].value == "'=Ana"  # jamais une formule
    for column, value in (("K", "450 000"), ("L", 60000), ("M", 390000.0)):
        sheet[f"{column}4"] = value
    sheet["N3"], sheet["N4"] = "CNSS", 60000
    sheet["O3"], sheet["O4"] = "Commentaire", "rien à signaler"
    sheet["B5"], sheet["K5"] = "Total", 450000  # ligne de total, sans référence
    out = io.BytesIO()
    book.save(out)
    written, rows = workbook.read(out.getvalue())
    assert written == period and len(rows) == 1
    assert (rows[0].gross, rows[0].deductions, rows[0].net) == (450000, 60000, 390000)
    assert rows[0].lines == (("CNSS", Decimal(60000)),)
    assert check(rows, PEOPLE)[0].problems == ()


def test_a_workbook_without_the_columns_is_refused() -> None:
    from openpyxl import Workbook

    book = Workbook()
    out = io.BytesIO()
    book.save(out)
    for data in (out.getvalue(), b"pas un classeur"):
        with pytest.raises(workbook.WorkbookRefusedError):
            workbook.read(data)


# --- Masse salariale : aucun groupe montré ne laisse reconnaître un salaire ---

A, B, C = (uuid.UUID(int=n) for n in (1, 2, 3))


def _shown(mass: policy.Mass) -> list[tuple[str, int, int]]:
    rows = [(str(g.department_id)[-1], g.headcount, int(g.total_xaf)) for g in mass.departments]
    if mass.others:
        rows.append(("autres", mass.others.headcount, int(mass.others.total_xaf)))
    return rows


@pytest.mark.parametrize(
    ("salaries", "total", "shown"),
    [
        # Personne sous contrat : rien.
        ([], None, []),
        # Décision du porteur (22/12/2026) : le total et chaque pôle, même d'une personne.
        ([(A, 100)], 100, [("1", 1, 100)]),
        ([(A, 100), (A, 200), (B, 300), (B, 400)], 1000, [("2", 2, 700), ("1", 2, 300)]),
        ([(A, 100), (A, 200), (B, 300)], 600, [("1", 2, 300), ("2", 1, 300)]),
        ([(A, 100), (B, 300), (C, 400)], 800, [("3", 1, 400), ("2", 1, 300), ("1", 1, 100)]),
        # Seules les personnes sans pôle forment « Autres pôles ».
        ([(None, 50), (A, 100), (A, 200)], 350, [("1", 2, 300), ("autres", 1, 50)]),
        ([(None, 50), (None, 70)], 120, [("autres", 2, 120)]),
    ],
)
def test_payroll_mass_shows_the_total_and_every_department(
    salaries: list[tuple[uuid.UUID | None, int]],
    total: int | None,
    shown: list[tuple[str, int, int]],
) -> None:
    mass = policy.payroll_mass([(d, Decimal(s)) for d, s in salaries])
    assert mass.total_xaf == (None if total is None else Decimal(total))
    assert _shown(mass) == shown


# --- Dépôt groupé : Jini propose la personne d'après le nom du fichier ---

EVA = policy.Person(uuid.UUID(int=10), "Éva", "Ondo Mézui", "E-0000AAAA")
EVE = policy.Person(uuid.UUID(int=11), "Ève", "Ondo", "E-0000BBBB")
LEO = policy.Person(uuid.UUID(int=12), "Léo", "Mba", "E-0000CCCC")


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("Fiche_Ondo-Mezui_Eva_2026-12.pdf", EVA.user_id),
        ("ONDO MÉZUI éva.pdf", EVA.user_id),
        ("leo mba.pdf", LEO.user_id),
        # La référence de paie l'emporte sur les noms.
        ("e-0000bbbb décembre.pdf", EVE.user_id),
        ("E-0000CCCC eva ondo mezui.pdf", LEO.user_id),
        # Le nom seul ne suffit pas, le prénom seul non plus.
        ("ondo.pdf", None),
        ("leo.pdf", None),
        # Deux personnes correspondent : la finance choisit.
        ("ondo mezui eva eve.pdf", None),
        ("scan001.pdf", None),
    ],
)
def test_the_payslip_file_names_its_person(filename: str, expected: uuid.UUID | None) -> None:
    assert policy.match_payslip(filename, [EVA, EVE, LEO]) == expected
