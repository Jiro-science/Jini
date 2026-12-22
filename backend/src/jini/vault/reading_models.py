"""Réponses des tâches de lecture (#169), partagées par la fiche du coffre-fort et ses routes."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel


class ReaderState(BaseModel):
    name: str
    read_at: datetime | None


class ReadingOut(BaseModel):
    id: uuid.UUID
    kind: str
    due_on: date
    message: str | None
    requested_at: datetime
    people: list[ReaderState]


class MyReadingOut(BaseModel):
    id: uuid.UUID
    kind: str
    due_on: date
    message: str | None
    requested_by: str
