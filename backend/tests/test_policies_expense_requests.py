"""Demandes de dépense (SPEC §5.3, §6.C, ADR-0066) : tableaux de cas."""

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest

from jini.policies.expense_requests import (
    Funding,
    Payee,
    PayeeStatus,
    Payment,
    Request,
    RequestStatus,
    ceiling,
    check_installments,
    engaged,
    exceeds,
    late_advance,
    may_add,
    may_change_payee,
    may_close,
    may_extend,
    may_justify,
    may_return,
    may_verify,
    may_withdraw,
    pay_by,
    payee_status,
    spread,
    status,
    until,
)
from jini.policies.expenses import ExpenseStatus

EMP, FIN, FIN2, HEAD = (uuid.uuid4() for _ in range(4))
TODAY = date(2027, 1, 15)
OK = ExpenseStatus.APPROVED


def d(value: int) -> Decimal:
    return Decimal(value)


def paid(amount: int, has_file: bool = True) -> Payment:
    return Payment(d(amount), "paid", has_file)


def request(*payments: Payment, granted: int = 1000, **extra: Any) -> Request:
    return Request(OK, d(granted), payments=payments, **extra)


def advance(*payments: Payment, spent: int | None = None, **extra: Any) -> Request:
    justified = None if spent is None else d(spent)
    return request(*payments, funding=Funding.ADVANCE, justified_xaf=justified, **extra)


@pytest.mark.parametrize(
    ("current", "expected", "reserved"),
    [
        (Request(ExpenseStatus.SUBMITTED, d(1000)), RequestStatus.SUBMITTED, 0),
        (Request(ExpenseStatus.PARTIALLY_APPROVED, d(9)), RequestStatus.PARTIALLY_APPROVED, 0),
        (Request(ExpenseStatus.BLOCKED, d(1000)), RequestStatus.BLOCKED, 0),
        (Request(ExpenseStatus.REJECTED, d(1000)), RequestStatus.REJECTED, 0),
        (Request(ExpenseStatus.CANCELLED, d(1000)), RequestStatus.CANCELLED, 0),
        (request(), RequestStatus.APPROVED, 1000),
        (request(until=TODAY), RequestStatus.APPROVED, 1000),  # le dernier jour compte
        (request(until=TODAY - timedelta(days=1)), RequestStatus.EXPIRED, 0),
        # Un versement : la demande n'expire plus.
        (request(paid(400), until=date(2026, 1, 1)), RequestStatus.PAYING, 600),
        (request(Payment(d(400))), RequestStatus.PAYING, 600),  # à payer : déjà compté
        (request(Payment(d(400), "cancelled")), RequestStatus.APPROVED, 1000),
        (request(paid(400, has_file=False)), RequestStatus.TO_JUSTIFY, 600),
        (request(paid(1050)), RequestStatus.PAYING, 0),  # dans la marge
        (request(paid(700), closed=True), RequestStatus.CLOSED, 0),  # réel plus bas : libéré
        (advance(paid(1000, has_file=False)), RequestStatus.TO_JUSTIFY, 0),
        (advance(paid(1000), spent=800), RequestStatus.TO_JUSTIFY, 0),  # 200 à rendre
        (advance(paid(800), spent=800), RequestStatus.PAYING, 0),
        (advance(paid(900), spent=1000), RequestStatus.PAYING, 100),  # 100 à compléter
    ],
)
def test_status_and_engaged(current: Request, expected: RequestStatus, reserved: int) -> None:
    assert status(current, TODAY) is expected
    assert engaged(current, TODAY) == d(reserved)


def test_advance_balance() -> None:
    assert advance(paid(1000), spent=800).to_return_xaf == d(200)
    assert advance(paid(1000), spent=1080).missing_xaf == d(80)
    # Le complément compte dès qu'il est enregistré.
    assert advance(paid(1000), Payment(d(80)), spent=1080).missing_xaf == 0
    assert request(paid(1000)).to_return_xaf == 0


@pytest.mark.parametrize(
    ("current", "amount", "why", "allowed"),
    [
        (request(), 1000, None, True),
        (request(), 1050, None, False),  # dans la marge : pourquoi obligatoire
        (request(), 1100, "Prix monté", True),  # marge comprise
        (request(), 1101, "Prix monté", False),  # au-delà : surplus
        (request(paid(400), paid(500)), 200, "Transport", True),  # le total compte
        (request(paid(400), paid(500)), 201, "Transport", False),
        (request(Payment(d(900), "cancelled")), 1000, None, True),
        (request(closed=True), 10, None, False),
        (request(until=date(2026, 1, 1)), 10, None, False),
        (Request(ExpenseStatus.SUBMITTED, d(1000)), 10, None, False),
        (advance(paid(1000), spent=800), 10, "Encore", False),  # rendre d'abord
        (advance(paid(1000), spent=1080), 80, "Taxi du retour", True),  # complément
    ],
)
def test_payments_never_exceed_the_grant(
    current: Request, amount: int, why: str | None, allowed: bool
) -> None:
    assert may_add(current, d(amount), 10, why, TODAY).allowed is allowed


def test_ceiling_rounds_down() -> None:
    assert ceiling(d(1005), 10) == d(1105)
    assert ceiling(d(1000), 0) == d(1000)


@pytest.mark.parametrize(
    ("parts", "refused"),
    [
        ([], False),
        ([(0, 400), (30, 600)], False),  # 40 % puis 60 %
        ([(0, 500), (30, 500)], False),
        ([(0, 501), (30, 499)], True),  # acompte au-delà de 50 %
        ([(0, 400), (30, 500)], True),  # total différent
        ([(0, 1000)], True),  # un seul versement n'est pas un échéancier
        ([(30, 400), (0, 600)], True),  # dans le désordre
        ([(-1, 400), (30, 600)], True),  # dans le passé
        ([(0, 0), (30, 1000)], True),
        ([(i, 10) for i in range(100)], True),
    ],
)
def test_installments(parts: list[tuple[int, int]], refused: bool) -> None:
    plan = [(TODAY + timedelta(days=days), d(amount)) for days, amount in parts]
    assert (check_installments(plan, d(1000), 50, TODAY) is not None) is refused


def test_engaged_follows_its_dates() -> None:
    first, second = date(2027, 1, 5), date(2027, 2, 5)
    plan = [(first, d(400)), (second, d(600))]
    # Rien de payé : l'échéance passée compte aujourd'hui.
    assert spread(plan, d(1000), TODAY) == [(TODAY, d(400)), (second, d(600))]
    # L'acompte payé, seul le solde reste réservé.
    assert spread(plan, d(600), TODAY) == [(second, d(600))]
    assert spread(plan, d(150), TODAY) == [(second, d(150))]
    assert spread(plan, d(0), TODAY) == []


@pytest.mark.parametrize(
    ("budget", "counted", "amount", "over"),
    [(1000, 900, 100, False), (1000, 900, 101, True), (None, 900, 10**9, False), (0, 0, 1, True)],
)
def test_exceeding_the_budget(budget: int | None, counted: int, amount: int, over: bool) -> None:
    limit = None if budget is None else d(budget)
    assert exceeds(limit, d(counted), d(amount)) is over


@pytest.mark.parametrize(
    ("actor", "current", "allowed"),
    [
        (EMP, Request(ExpenseStatus.SUBMITTED, d(1000)), True),
        (EMP, Request(ExpenseStatus.BLOCKED, d(1000)), True),
        (EMP, request(), True),
        (EMP, request(Payment(d(10))), True),  # rien de payé encore
        (EMP, request(paid(10)), False),
        (HEAD, request(), False),
        (EMP, request(closed=True), False),
        (EMP, Request(ExpenseStatus.REJECTED, d(1000)), False),
        (EMP, request(until=date(2026, 1, 1)), False),
    ],
)
def test_withdrawing(actor: uuid.UUID, current: Request, allowed: bool) -> None:
    assert may_withdraw(actor, EMP, current, TODAY).allowed is allowed


@pytest.mark.parametrize(
    ("actor", "current", "why", "allowed"),
    [
        (FIN, request(paid(700)), None, True),
        (FIN2, request(paid(700)), None, False),  # la personne concernée
        (EMP, request(paid(700)), None, False),
        (FIN, request(), None, False),
        (FIN, request(paid(700), Payment(d(10))), None, False),
        (FIN, request(paid(700, has_file=False)), None, False),
        (FIN, advance(paid(1000)), "Perdu", False),  # jamais justifiée : reste ouverte
        (FIN, advance(paid(1000), spent=900), None, False),
        (FIN, advance(paid(1000), spent=1100), None, False),
        (FIN, advance(paid(1000), spent=1100), "Pris en charge par l'employé", True),
        (FIN, advance(paid(900), spent=900), None, True),
        (FIN, request(paid(700), surplus_waiting=True), None, False),
        (FIN, request(paid(700), closed=True), None, False),
    ],
)
def test_closing(actor: uuid.UUID, current: Request, why: str | None, allowed: bool) -> None:
    assert may_close(actor, frozenset({FIN}), current, why, TODAY).allowed is allowed


def test_justifying_and_returning() -> None:
    assert may_justify(advance(paid(1000)), TODAY).allowed
    assert not may_justify(advance(), TODAY).allowed
    assert not may_justify(request(paid(1000)), TODAY).allowed
    rest = advance(paid(1000), spent=800)
    assert may_return(FIN, frozenset({FIN}), rest).allowed
    assert not may_return(EMP, frozenset({FIN}), rest).allowed
    assert not may_return(FIN, frozenset({FIN}), advance(paid(800), spent=800)).allowed


@pytest.mark.parametrize(
    ("actor", "current", "allowed"),
    [
        (HEAD, request(until=TODAY + timedelta(days=7)), True),
        (HEAD, request(until=TODAY + timedelta(days=8)), False),
        (HEAD, request(until=TODAY - timedelta(days=30)), True),  # déjà expirée
        (EMP, request(until=TODAY), False),
        (HEAD, request(), False),
        (HEAD, request(paid(1), until=TODAY), False),
    ],
)
def test_extending(actor: uuid.UUID, current: Request, allowed: bool) -> None:
    assert may_extend(actor, frozenset({HEAD}), current, TODAY).allowed is allowed


def test_expiry_can_be_turned_off() -> None:
    assert until(TODAY, 90) == TODAY + timedelta(days=90)
    assert until(TODAY, 0) is None


@pytest.mark.parametrize(
    ("current", "days", "late"),
    [
        (advance(), 2, False),
        (advance(), 1, True),
        (advance(), 0, True),
        (advance(paid(500)), 0, False),
        (request(), 0, False),
        (advance(closed=True), 0, False),
    ],
)
def test_late_advance(current: Request, days: int, late: bool) -> None:
    assert late_advance(current, TODAY + timedelta(days=days), TODAY) is late


@pytest.mark.parametrize(
    ("current", "plan", "expected"),
    [
        # Dès l'accord, que ce soit une avance ou un achat payé par l'entreprise.
        (advance(), [], TODAY),
        (request(), [], TODAY),
        (request(funding=Funding.REFUND), [], None),
        (request(closed=True), [], None),
        (request(until=TODAY - timedelta(days=1)), [], None),
        (request(paid(1000)), [], None),
        (advance(paid(500), spent=500), [], None),
        # Achat en plusieurs fois sans échéancier : chaque facture lance le paiement suivant.
        (request(paid(400)), [], None),
        # Échéancier : une semaine avant, puis tant que ce n'est pas versé.
        (request(), [8], None),
        (request(), [7, 30], TODAY + timedelta(days=7)),
        (request(), [-3, 30], TODAY - timedelta(days=3)),
        (request(paid(400)), [-3, 30], None),
        (request(paid(400)), [-30, 5], TODAY + timedelta(days=5)),
        (request(Payment(d(400), "cancelled")), [-30, 5], TODAY - timedelta(days=30)),
        (request(paid(400), paid(400)), [-30, -5], None),
    ],
)
def test_when_the_finance_must_pay(
    current: Request, plan: list[int], expected: date | None
) -> None:
    days = [TODAY + timedelta(days=n) for n in plan]
    assert pay_by(current, TODAY, days, TODAY) == expected


def test_a_new_bank_account_is_verified_again() -> None:
    first, second = uuid.uuid4(), uuid.uuid4()
    finance = frozenset({FIN, FIN2})
    known = Payee(first, EMP, frozenset({first}))
    assert payee_status(known) is PayeeStatus.VERIFIED
    changed = Payee(second, FIN, frozenset({first}))
    assert payee_status(changed) is PayeeStatus.TO_VERIFY
    assert not may_verify(FIN, changed, finance).allowed  # a saisi les coordonnées
    assert may_verify(FIN2, changed, finance).allowed
    assert not may_verify(FIN, changed, frozenset({FIN})).allowed
    assert not may_verify(EMP, changed, finance).allowed
    assert not may_verify(FIN2, known, finance).allowed
    assert payee_status(Payee(None, EMP)) is PayeeStatus.TO_VERIFY
    assert payee_status(Payee(None, EMP, frozenset({None}))) is PayeeStatus.VERIFIED
    gone = Payee(first, EMP, frozenset({first}), archived=True)
    assert payee_status(gone) is PayeeStatus.ARCHIVED
    assert not may_change_payee(FIN, EMP, gone, finance).allowed
    assert may_change_payee(EMP, EMP, known, finance).allowed
    assert not may_change_payee(HEAD, EMP, known, finance).allowed
