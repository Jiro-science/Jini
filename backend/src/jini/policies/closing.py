"""Clôture mensuelle calendaire (SPEC §4.5, D17).

- Le mois M est clôturé à la fin du mois M + `lag` (réglage `closing_lag_months`, 1 par défaut :
  « fin du mois M+1 ») ; ensuite il est **figé** : seule une écriture de correction est possible,
  et elle porte sur le mois ouvert (les totaux d'un mois figé ne bougent plus).
- Une dépense approuvée après la clôture de son mois est rattachée au **premier mois ouvert** à la
  date de son approbation.
- Rapport mensuel **provisoire** tant que le mois est ouvert, **définitif** ensuite.
Interface pure ; tests/test_policies_closing.py en est la spécification.
"""

from datetime import date


def month_start(day: date) -> date:
    return day.replace(day=1)


def add_months(month: date, count: int) -> date:
    index = month.year * 12 + month.month - 1 + count
    return date(index // 12, index % 12 + 1, 1)


def closes_on(month: date, lag: int) -> date:
    """Premier jour où le mois est clôturé (le lendemain de la fin du mois M + lag)."""
    return add_months(month_start(month), lag + 1)


def is_closed(month: date, today: date, lag: int) -> bool:
    return today >= closes_on(month, lag)


def first_open(today: date, lag: int) -> date:
    """Le plus ancien mois encore ouvert à cette date."""
    return add_months(month_start(today), -lag)


def accounting_month(spent_on: date, approved_on: date, lag: int) -> date:
    """Mois de rattachement d'une dépense approuvée : le sien s'il était ouvert à l'approbation,
    sinon le premier mois ouvert."""
    return max(month_start(spent_on), first_open(approved_on, lag))


def entry_month(period: date, today: date, lag: int) -> date | None:
    """Mois d'une écriture saisie aujourd'hui : son mois s'il est ouvert, sinon None (figé)."""
    month = month_start(period)
    return None if is_closed(month, today, lag) else month


def correction_month(original: date, today: date, lag: int) -> date:
    """Une correction porte sur le mois corrigé s'il est ouvert, sinon sur le mois ouvert."""
    return max(month_start(original), first_open(today, lag))
