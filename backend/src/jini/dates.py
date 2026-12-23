"""Dates saisies et date du jour.

Une année d'avant 2000 (1900, 0206…) est une faute de frappe, refusée. La borne est large exprès :
ce n'est pas une règle de gestion, seulement un garde-fou. Un bien (terrain, immeuble) peut être
plus ancien.
"""

from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from pydantic import Field

EntryDate = Annotated[date, Field(ge=date(2000, 1, 1))]
AcquiredDate = Annotated[date, Field(ge=date(1950, 1, 1))]

# Gabon : une heure de plus que l'UTC, sans heure d'été.
LIBREVILLE = timezone(timedelta(hours=1), "WAT")


def local_day(at: datetime) -> date:
    """La date du jour à Libreville : entre minuit et 1 h, l'UTC est encore la veille."""
    return at.astimezone(LIBREVILLE).date()
