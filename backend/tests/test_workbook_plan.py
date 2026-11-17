"""Plan d'import du classeur avec les paramètres choisis : tableaux de cas, noms inventés."""

from datetime import date
from decimal import Decimal

import pytest
from test_workbook_preview import _full_workbook

from jini.capital.workbook_plan import (
    ChargesNature,
    Excess,
    ExcessChoice,
    Settings,
    phase_columns,
    plan_workbook,
    shares_for,
)
from jini.capital.workbook_preview import Kind, preview_workbook

KNOWN = {"awa exemple", "bilal fictif"}
DAY = date(2025, 11, 1)
PRICES = {"application phase 1": Decimal(1000), "application phase 2": Decimal(1000)}


def _plan(settings: Settings, known: set[str] = KNOWN) -> dict[tuple[str, int], object]:
    tables, _ = preview_workbook(_full_workbook(), known)
    return {(p.sheet, p.line): p for p in plan_workbook(tables, settings)}


@pytest.mark.parametrize(
    ("amount", "price", "expected"),
    [
        (Decimal(438000), Decimal(2000), 219),
        (Decimal(438000), Decimal(10000), None),  # 43,8 : jamais d'arrondi
        (Decimal(0), Decimal(1000), 0),
        (Decimal(1000), Decimal(0), None),
        (Decimal("1500.25"), Decimal("0.5"), None),  # 3 000,5
    ],
)
def test_shares_only_when_the_division_is_exact(
    amount: Decimal, price: Decimal, expected: int | None
) -> None:
    assert shares_for(amount, price) == expected


def test_nothing_is_ready_without_the_parameters() -> None:
    plans = _plan(Settings())
    awa = plans[("Feuil1", 8)]
    assert not awa.ready and "valeur d'une action à saisir" in awa.blocking  # type: ignore[attr-defined]
    charges = plans[("Feuil2", 14)]
    assert any("nature" in b for b in charges.blocking)  # type: ignore[attr-defined]
    promise = plans[("Feuil3", 9)]
    assert any("prix de l'action" in b for b in promise.blocking)  # type: ignore[attr-defined]


def test_a_division_that_is_not_exact_blocks_the_line() -> None:
    awa = _plan(Settings(share_value=Decimal(10000), occurred_on=DAY))[("Feuil1", 8)]
    assert awa.subscribe == []  # type: ignore[attr-defined]
    assert any("ne tombe pas juste" in b for b in awa.blocking)  # type: ignore[attr-defined]


def test_an_excess_waits_for_a_choice_then_follows_it() -> None:
    base = Settings(share_value=Decimal(2000), occurred_on=DAY)
    awa = _plan(base)[("Feuil1", 8)]
    assert awa.excess == Decimal(194000)  # type: ignore[attr-defined]
    assert any("excédent" in b for b in awa.blocking)  # type: ignore[attr-defined]
    extra = Settings(
        share_value=Decimal(2000),
        occurred_on=DAY,
        excess={("Feuil1", 8): Excess(ExcessChoice.ADDITIONAL_SUBSCRIPTION, "Décidé en AG")},
    )
    awa = _plan(extra)[("Feuil1", 8)]
    assert awa.ready  # type: ignore[attr-defined]
    assert [(s.shares, s.subscribed, s.paid) for s in awa.subscribe] == [  # type: ignore[attr-defined]
        (219, Decimal(438000), Decimal(438000)),
        (97, Decimal(194000), Decimal(194000)),
    ]
    donation = Settings(
        share_value=Decimal(2000),
        occurred_on=DAY,
        excess={("Feuil1", 8): Excess(ExcessChoice.DONATION, "Don de l'associée")},
    )
    awa = _plan(donation)[("Feuil1", 8)]
    assert awa.ready and len(awa.subscribe) == 1  # type: ignore[attr-defined]


def test_unpaid_subscription_and_unknown_person() -> None:
    settings = Settings(share_value=Decimal(2000), occurred_on=DAY)
    bilal = _plan(settings)[("Feuil1", 9)]
    assert [(s.shares, s.paid) for s in bilal.subscribe] == [(146, Decimal(0))]  # type: ignore[attr-defined]
    unknown = _plan(settings, known=set())[("Feuil1", 9)]
    assert any("inconnue" in b for b in unknown.blocking)  # type: ignore[attr-defined]


def test_the_date_is_required_before_any_movement() -> None:
    bilal = _plan(Settings(share_value=Decimal(2000)))[("Feuil1", 9)]
    assert any("date des apports" in b for b in bilal.blocking)  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("nature", "subscribes"),
    [
        (ChargesNature.DONATION, False),
        (ChargesNature.CURRENT_ACCOUNT, False),
        (ChargesNature.LOAN, False),
        (ChargesNature.CAPITAL_CONTRIBUTION, True),
    ],
)
def test_fixed_charges_follow_the_chosen_nature(nature: ChargesNature, subscribes: bool) -> None:
    # Awa : 144 150 + 96 600 = 240 750 versés ; 240 750 ÷ 50 = 4 815 actions.
    settings = Settings(share_value=Decimal(50), charges_nature=nature, occurred_on=DAY)
    awa = _plan(settings)[("Feuil2", 14)]
    assert awa.amount == Decimal(240750)  # type: ignore[attr-defined]
    assert awa.ready  # type: ignore[attr-defined]
    assert bool(awa.subscribe) is subscribes  # type: ignore[attr-defined]


def test_promises_are_computed_per_phase_price() -> None:
    tables, _ = preview_workbook(_full_workbook(), KNOWN)
    assert phase_columns(tables) == ["application phase 1", "application phase 2"]
    awa = _plan(Settings(phase_prices=PRICES))[("Feuil3", 9)]
    assert awa.promised == {"application phase 1": 540, "application phase 2": 2386}  # type: ignore[attr-defined]
    assert awa.subscribe == []  # type: ignore[attr-defined]  # jamais au registre
    odd = _plan(Settings(phase_prices={**PRICES, "application phase 2": Decimal(7)}))
    assert not odd[("Feuil3", 9)].ready  # type: ignore[attr-defined]


def test_loans_are_kept_not_registered() -> None:
    eve = _plan(Settings())[("Feuil4", 6)]
    assert eve.kind is Kind.COMPANY_LOANS and eve.amount == Decimal(1000000)  # type: ignore[attr-defined]
    assert eve.subscribe == [] and eve.ready  # type: ignore[attr-defined]
