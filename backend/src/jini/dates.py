"""Dates saisies : une année d'avant 2000 (1900, 0206…) est une faute de frappe, refusée.

La borne est large exprès : ce n'est pas une règle de gestion, seulement un garde-fou.
"""

from datetime import date
from typing import Annotated

from pydantic import Field

EntryDate = Annotated[date, Field(ge=date(2000, 1, 1))]
