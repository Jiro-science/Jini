"""Dates saisies et date du jour.

Une année d'avant 2000 ou d'après 2099 (1900, 0206, 9999…) est une faute de frappe, refusée. La
borne est large exprès : ce n'est pas une règle de gestion, seulement un garde-fou. La paie et les
biens, eux, ne remontent pas avant la création de TaxiPay (porteur, 24/12/2026, ADR-0057).
"""

from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from pydantic import Field

EntryDate = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2099, 12, 31))]
# Un mois saisi (« 2026-12 »), dans les mêmes bornes.
MONTH_PATTERN = r"^20\d{2}-(0[1-9]|1[0-2])$"
COMPANY_START = date(2025, 1, 1)
AcquiredDate = Annotated[date, Field(ge=COMPANY_START)]

# Gabon : une heure de plus que l'UTC, sans heure d'été.
LIBREVILLE = timezone(timedelta(hours=1), "WAT")


def local_day(at: datetime) -> date:
    """La date du jour à Libreville : entre minuit et 1 h, l'UTC est encore la veille."""
    return at.astimezone(LIBREVILLE).date()
