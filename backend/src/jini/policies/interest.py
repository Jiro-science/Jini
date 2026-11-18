"""Intérêts des prêts à l'entreprise (SPEC §6.B) : calcul paramétrable, indicatif.

La règle n'est pas fixée (porteur, 18/11/2026 : « je ne sais pas, mets paramétrable ») : chaque
prêt reçoit une méthode, proposée par la finance et validée par le Président si le réglage
`loan_interest_needs_president` l'exige :
- `none` : aucun intérêt calculé (par défaut) ;
- `simple` : intérêts sur le capital restant dû ;
- `compound` : intérêts capitalisés à chaque date anniversaire mensuelle du prêt.
Le taux est le taux mensuel convenu (en %). Base de jours : `30_360` (mois de 30 jours, convention
européenne) ou `actual_365` (jours réels, année de 365 jours). Les intérêts versés réduisent
d'abord les intérêts courus du mois, puis les intérêts capitalisés. Le résultat est arrondi au
franc (calcul indicatif affiché, jamais une écriture).
Interface pure ; tests/test_policies_interest.py en est la spécification.
"""

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

METHODS = ("none", "simple", "compound")
DAY_COUNTS = ("30_360", "actual_365")


@dataclass(frozen=True)
class Payment:
    on: date
    kind: str  # "principal" ou "interest"
    amount_xaf: Decimal


def add_months(start: date, months: int) -> date:
    month = start.month - 1 + months
    year = start.year + month // 12
    month = month % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def months_between(start: date, end: date, day_count: str) -> Decimal:
    """Durée en mois selon la base de jours."""
    if day_count == "actual_365":
        return Decimal((end - start).days) * 12 / Decimal(365)
    d1, d2 = min(start.day, 30), min(end.day, 30)
    days = (end.year - start.year) * 360 + (end.month - start.month) * 30 + (d2 - d1)
    return Decimal(days) / 30


def interest_due(
    principal_xaf: Decimal,
    monthly_rate_percent: Decimal | None,
    method: str,
    day_count: str,
    granted_on: date,
    payments: list[Payment],
    as_of: date,
) -> Decimal:
    """Intérêts courus non versés à la date donnée (0 sans méthode ni taux)."""
    if method == "none" or not monthly_rate_percent or as_of <= granted_on:
        return Decimal(0)
    rate = monthly_rate_percent / 100
    events: list[tuple[date, int, Payment | None]] = [
        (p.on, 1, p) for p in payments if granted_on <= p.on <= as_of
    ]
    if method == "compound":
        n = 1
        while (anniversary := add_months(granted_on, n)) <= as_of:
            events.append((anniversary, 0, None))
            n += 1
    events.sort(key=lambda item: (item[0], item[1]))
    principal, capitalized, pending = principal_xaf, Decimal(0), Decimal(0)
    cursor = granted_on

    def accrue(until: date) -> None:
        nonlocal pending, cursor
        if until > cursor:
            base = principal + (capitalized if method == "compound" else 0)
            pending += max(base, Decimal(0)) * rate * months_between(cursor, until, day_count)
            cursor = until

    for on, _, payment in events:
        accrue(on)
        if payment is None:  # date anniversaire : capitalisation
            capitalized += pending
            pending = Decimal(0)
        elif payment.kind == "principal":
            principal -= payment.amount_xaf
        else:
            paid = payment.amount_xaf
            used = min(paid, pending)
            pending -= used
            capitalized -= min(paid - used, capitalized)
    accrue(as_of)
    return (capitalized + pending).quantize(Decimal(1), rounding=ROUND_HALF_UP)
