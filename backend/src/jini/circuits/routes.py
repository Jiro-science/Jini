"""Circuits de validation réglables : routes (porteur, 18/11/2026).

- `GET /api/settings/circuits` : pour chaque circuit, ses étapes en vigueur (qui, combien,
  au-dessus du seuil) et s'il s'agit du circuit de la SPEC ; ceux qui lisent les réglages.
- `POST /api/settings/circuits` : le Président change un circuit, avec un pourquoi ;
  authentification récente, audité et ancré immédiatement, effet immédiat.
Les garde-fous ne se règlent pas (personne ne valide sa propre opération ; blocage et alerte).
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.circuits.models import CircuitRuleChange
from jini.circuits.service import DEFAULTS, rules_for
from jini.db.session import db_session
from jini.entries import EntryModel
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.integrity.anchoring import request_anchor
from jini.policies import circuits

router = APIRouter(tags=["circuits"])
DB = Annotated[Session, Depends(db_session, scope="function")]
CircuitName = Literal["expense", "capital"]


class StepModel(BaseModel):
    pools: list[str] = Field(min_length=1, max_length=len(circuits.POOLS))
    count: int = Field(ge=1, le=circuits.MAX_COUNT)
    above_threshold: bool = False


class CircuitOut(BaseModel):
    circuit: str
    steps: list[StepModel]
    # Rôles qu'une étape de ce circuit peut mobiliser.
    pools: list[str]
    is_default: bool
    # Seuil : seules les dépenses en ont un (réglage `expense_double_validation_xaf`).
    has_threshold: bool


class CircuitList(BaseModel):
    circuits: list[CircuitOut]
    pools: list[str]
    max_count: int
    max_steps: int


class CircuitIn(EntryModel):
    circuit: CircuitName
    steps: list[StepModel] = Field(min_length=1, max_length=circuits.MAX_STEPS)
    rationale: str = Field(min_length=3, max_length=500)


def _steps(rules: circuits.Rules) -> list[StepModel]:
    return [
        StepModel(pools=list(s.pools), count=s.count, above_threshold=s.above_threshold)
        for s in rules.steps
    ]


def _out(db: Session, name: str) -> CircuitOut:
    rules = rules_for(db, name)
    default = DEFAULTS[name]
    return CircuitOut(
        circuit=name,
        steps=_steps(rules),
        is_default=circuits.dumps(rules) == circuits.dumps(default),
        pools=list(circuits.CIRCUIT_POOLS[name]),
        has_threshold=name == "expense",
    )


@router.get("/settings/circuits", response_model=CircuitList)
def list_circuits(
    session: Annotated[CurrentSession, requires(Permission.SETTINGS_READ)], db: DB
) -> CircuitList:
    return CircuitList(
        circuits=[_out(db, name) for name in DEFAULTS],
        pools=list(circuits.POOLS),
        max_count=circuits.MAX_COUNT,
        max_steps=circuits.MAX_STEPS,
    )


@router.post("/settings/circuits", response_model=CircuitOut)
def change_circuit(
    request: Request,
    body: CircuitIn,
    session: Annotated[
        CurrentSession, requires(Permission.SETTINGS_MANAGE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> CircuitOut:
    base = DEFAULTS[body.circuit]
    rules = circuits.Rules(
        tuple(
            circuits.make_step(
                tuple(s.pools), s.count, s.above_threshold and body.circuit == "expense"
            )
            for s in body.steps
        ),
        base.skip_conflicted_pool,
    )
    problem = circuits.validate(rules, circuits.CIRCUIT_POOLS[body.circuit])
    if problem:
        raise HTTPException(status_code=422, detail={"code": "circuit_invalid", "message": problem})
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('jini.circuits', 0))"))
    instant = now(request)
    row = CircuitRuleChange(
        circuit=body.circuit,
        config=circuits.dumps(rules),
        rationale=body.rationale.strip(),
        changed_by=session.user_id,
        changed_at=instant,
    )
    db.add(row)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="circuit.changed",
        actor_id=session.user_id,
        resource_type="circuit",
        resource_id=row.id,
        occurred_at=instant,
        after={"circuit": body.circuit, "steps": len(rules.steps)},
        rationale=row.rationale,
        context=Context(
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        ),
    )
    request_anchor(db, "circuit.changed", instant)
    return _out(db, body.circuit)
