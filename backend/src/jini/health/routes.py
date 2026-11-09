"""Route de santé, publique : elle ne révèle que l'état de l'API, jamais de détail interne."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from jini.identity.permissions import PUBLIC

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"]


@router.get("/health", response_model=HealthResponse, dependencies=[PUBLIC])
def health() -> HealthResponse:
    return HealthResponse(status="ok")
