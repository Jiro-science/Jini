"""Objectifs : routes (SPEC §6.G, lot 5).

- `GET /api/objectives` : les objectifs visibles selon leur confidentialité (policies.objectives),
  avec statut, priorité, avancement, déclinaisons et historique.
- `POST /api/objectives` : créer (la direction), avec pôles concernés et porteur.
- `POST /api/objectives/{id}/status|priority` et `POST /api/objectives/{id}/items`,
  `POST /api/objectives/items/{item_id}/status` : le porteur et les pôles concernés seulement.
Tout est en ajout seul et audité ; un objectif invisible reste introuvable (404).
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.models import Shareholder
from jini.db.session import db_session
from jini.identity.models import FunctionAssignment, User
from jini.identity.permissions import Permission, requires, session_roles
from jini.identity.roles import Capacity, Function
from jini.identity.sessions import CurrentSession, now
from jini.objectives.models import Objective, ObjectiveDepartment, ObjectiveEvent, ObjectiveItem
from jini.organisation.models import Department, PersonProfile
from jini.policies import objectives as policy

router = APIRouter(tags=["objectives"])
DB = Annotated[Session, Depends(db_session, scope="function")]
NOT_FOUND = {"code": "objective_not_found", "message": "Objectif introuvable."}
MANAGEMENT = frozenset(
    {Function.PRESIDENT, Function.GENERAL_MANAGER, Function.FINANCE, Function.DEPARTMENT_HEAD}
)


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _text(value: str) -> str:
    value = " ".join(value.split())
    if len(value) < 3:
        raise ValueError("texte trop court")
    return value


def _viewer(db: Session, session: CurrentSession, at: datetime) -> policy.Viewer:
    user_id = session.user_id
    roles = session_roles(db, session, at)
    departments = frozenset(
        d
        for d in db.scalars(
            select(FunctionAssignment.department_id).where(
                FunctionAssignment.user_id == user_id,
                FunctionAssignment.department_id.is_not(None),
                FunctionAssignment.started_at <= at,
                or_(FunctionAssignment.ended_at.is_(None), FunctionAssignment.ended_at > at),
            )
        )
        if d is not None
    )
    shareholder = (
        Capacity.EXTERNAL_SHAREHOLDER in roles.capacities
        or db.scalar(select(Shareholder.id).where(Shareholder.user_id == user_id)) is not None
    )
    return policy.Viewer(
        user_id,
        management=bool(roles.functions & MANAGEMENT),
        founder=Capacity.FOUNDER in roles.capacities,
        shareholder=shareholder and bool(roles.capacities),
        departments=departments if roles.functions else frozenset(),
        tech_admin=Function.TECH_ADMIN in roles.functions,
    )


def _departments(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, set[uuid.UUID]]:
    found: dict[uuid.UUID, set[uuid.UUID]] = {i: set() for i in ids}
    if ids:
        for link in db.scalars(
            select(ObjectiveDepartment).where(ObjectiveDepartment.objective_id.in_(ids))
        ):
            found[link.objective_id].add(link.department_id)
    return found


def _as_policy(row: Objective, departments: set[uuid.UUID]) -> policy.Objective:
    return policy.Objective(row.owner_id, row.confidentiality, frozenset(departments))


class ItemOut(BaseModel):
    id: uuid.UUID
    title: str
    status: str


class EventOut(BaseModel):
    field: str
    value: str
    reason: str | None
    item: str | None
    actor: str
    occurred_at: datetime


class ObjectiveOut(BaseModel):
    id: uuid.UUID
    title: str
    # Détails : le porteur, la direction et les fondateurs (porteur, 18/11/2026) ; sinon vides.
    details: bool
    rationale: str | None
    confidentiality: str
    owner: str
    departments: list[str]
    status: str
    priority: str
    progress: Decimal | None
    items: list[ItemOut]
    history: list[EventOut]
    can_edit: bool


class Option(BaseModel):
    id: uuid.UUID
    name: str


class ObjectiveView(BaseModel):
    objectives: list[ObjectiveOut]
    can_create: bool
    departments: list[Option]
    people: list[Option]


def _names(db: Session) -> dict[uuid.UUID, str]:
    return {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
        )
    }


def _out(db: Session, rows: list[Objective], viewer: policy.Viewer) -> list[ObjectiveOut]:
    ids = [r.id for r in rows]
    departments = _departments(db, ids)
    department_names = {d.id: d.name for d in db.scalars(select(Department))}
    names = _names(db)
    items: dict[uuid.UUID, list[ObjectiveItem]] = {i: [] for i in ids}
    item_titles: dict[uuid.UUID, str] = {}
    if ids:
        for item in db.scalars(
            select(ObjectiveItem)
            .where(ObjectiveItem.objective_id.in_(ids))
            .order_by(ObjectiveItem.created_at)
        ):
            items[item.objective_id].append(item)
            item_titles[item.id] = item.title
    status: dict[uuid.UUID, str] = {}
    priority: dict[uuid.UUID, str] = {}
    item_status: dict[uuid.UUID, str] = {}
    history: dict[uuid.UUID, list[ObjectiveEvent]] = {i: [] for i in ids}
    if ids:
        for event in db.scalars(
            select(ObjectiveEvent)
            .where(ObjectiveEvent.objective_id.in_(ids))
            .order_by(ObjectiveEvent.seq)
        ):
            history[event.objective_id].append(event)
            if event.item_id is not None:
                item_status[event.item_id] = event.value
            elif event.field == "status":
                status[event.objective_id] = event.value
            else:
                priority[event.objective_id] = event.value
    result = []
    for r in rows:
        own_items = items[r.id]
        shown = policy.may_see_details(viewer, _as_policy(r, departments[r.id]))
        result.append(
            ObjectiveOut(
                id=r.id,
                title=r.title,
                details=shown,
                rationale=r.rationale if shown else None,
                confidentiality=r.confidentiality,
                owner=names.get(r.owner_id, ""),
                departments=sorted(department_names.get(d, "") for d in departments[r.id])
                if shown
                else [],
                status=status.get(r.id, "to_do"),
                priority=priority.get(r.id, "medium"),
                progress=policy.progress([item_status.get(i.id, "to_do") for i in own_items]),
                items=[
                    ItemOut(id=i.id, title=i.title, status=item_status.get(i.id, "to_do"))
                    for i in own_items
                ]
                if shown
                else [],
                history=[
                    EventOut(
                        field=e.field,
                        value=e.value,
                        reason=e.reason,
                        item=item_titles.get(e.item_id) if e.item_id else None,
                        actor=names.get(e.actor_id, ""),
                        occurred_at=e.occurred_at,
                    )
                    for e in reversed(history[r.id])
                ]
                if shown
                else [],
                can_edit=policy.may_edit(viewer, _as_policy(r, departments[r.id])).allowed,
            )
        )
    return result


def _visible(db: Session, viewer: policy.Viewer) -> list[Objective]:
    rows = list(db.scalars(select(Objective).order_by(Objective.created_at.desc())))
    departments = _departments(db, [r.id for r in rows])
    return [r for r in rows if policy.may_see(viewer, _as_policy(r, departments[r.id]))]


def visible_objectives(db: Session, session: CurrentSession, at: datetime) -> list[Objective]:
    """Objectifs que cette personne voit, pour y lier autre chose."""
    return _visible(db, _viewer(db, session, at))


@router.get("/objectives", response_model=ObjectiveView)
def objectives(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.OBJECTIVES_USE)],
    db: DB,
) -> ObjectiveView:
    viewer = _viewer(db, session, now(request))
    can_create = policy.may_create(viewer).allowed
    active = set(db.scalars(select(User.id).where(User.status == "active")))
    return ObjectiveView(
        objectives=_out(db, _visible(db, viewer), viewer),
        can_create=can_create,
        departments=[
            Option(id=d.id, name=d.name)
            for d in db.scalars(select(Department).where(Department.active.is_(True)))
        ]
        if can_create
        else [],
        people=sorted(
            (Option(id=u, name=n) for u, n in _names(db).items() if u in active),
            key=lambda o: o.name,
        )
        if can_create
        else [],
    )


Priority = Literal["low", "medium", "high", "urgent"]


class ObjectiveIn(BaseModel):
    title: str = Field(max_length=200)
    rationale: str = Field(max_length=1000)
    confidentiality: Literal["all", "management_and_shareholders", "founders"] = "all"
    priority: Priority = "medium"
    owner_id: uuid.UUID | None = None
    department_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    items: list[Annotated[str, Field(max_length=200)]] = Field(default_factory=list, max_length=30)

    _texts = field_validator("title", "rationale")(_text)

    @field_validator("items")
    @classmethod
    def _items(cls, values: list[str]) -> list[str]:
        return [_text(v) for v in values]


def _event(
    db: Session,
    request: Request,
    objective: Objective,
    actor: uuid.UUID,
    at: datetime,
    field: str,
    value: str,
    reason: str | None = None,
    item: uuid.UUID | None = None,
) -> None:
    db.add(
        ObjectiveEvent(
            objective_id=objective.id,
            item_id=item,
            field=field,
            value=value,
            reason=reason,
            actor_id=actor,
            occurred_at=at,
        )
    )
    record_event(
        db,
        category=Category.BUSINESS,
        action=f"objective.{field}",
        actor_id=actor,
        resource_type="objective",
        resource_id=objective.id,
        occurred_at=at,
        after={"value": value, "item_id": str(item) if item else None},
        rationale=reason,
        context=_context(request),
    )


@router.post("/objectives", response_model=ObjectiveOut, status_code=201)
def create(
    request: Request,
    body: ObjectiveIn,
    session: Annotated[CurrentSession, requires(Permission.OBJECTIVES_USE, csrf=True)],
    db: DB,
) -> ObjectiveOut:
    instant = now(request)
    viewer = _viewer(db, session, instant)
    allowed = policy.may_create(viewer)
    if not allowed.allowed:
        raise _refused(403, "objective_create_refused", allowed.reason or "Refusé.")
    owner = body.owner_id or session.user_id
    person = db.get(User, owner)
    if person is None or person.status != "active":
        raise _refused(422, "person_not_found", "Porteur introuvable.")
    for department in body.department_ids:
        if db.get(Department, department) is None:
            raise _refused(422, "department_not_found", "Pôle introuvable.")
    row = Objective(
        title=body.title,
        rationale=body.rationale,
        confidentiality=body.confidentiality,
        owner_id=owner,
        created_by=session.user_id,
        created_at=instant,
    )
    db.add(row)
    db.flush()
    for department in dict.fromkeys(body.department_ids):
        db.add(ObjectiveDepartment(objective_id=row.id, department_id=department))
    for title in body.items:
        db.add(
            ObjectiveItem(
                objective_id=row.id, title=title, created_by=session.user_id, created_at=instant
            )
        )
    _event(db, request, row, session.user_id, instant, "status", "to_do")
    _event(db, request, row, session.user_id, instant, "priority", body.priority)
    db.flush()
    return _out(db, [row], viewer)[0]


def _editable(
    request: Request, db: Session, session: CurrentSession, objective_id: uuid.UUID
) -> tuple[Objective, policy.Viewer, datetime]:
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.objective.{objective_id}"},
    )
    instant = now(request)
    viewer = _viewer(db, session, instant)
    row = db.get(Objective, objective_id)
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    departments = _departments(db, [row.id])[row.id]
    if not policy.may_see(viewer, _as_policy(row, departments)):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    allowed = policy.may_edit(viewer, _as_policy(row, departments))
    if not allowed.allowed:
        raise _refused(403, "objective_edit_refused", allowed.reason or "Refusé.")
    return row, viewer, instant


def _current(db: Session, objective_id: uuid.UUID, item: uuid.UUID | None, field: str) -> str:
    query = select(ObjectiveEvent.value).where(
        ObjectiveEvent.objective_id == objective_id, ObjectiveEvent.field == field
    )
    query = query.where(
        ObjectiveEvent.item_id == item if item else ObjectiveEvent.item_id.is_(None)
    )
    found = db.scalar(query.order_by(ObjectiveEvent.seq.desc()).limit(1))
    return found or ("to_do" if field == "status" else "medium")


class StatusIn(BaseModel):
    status: Literal["to_do", "in_progress", "blocked", "achieved", "abandoned"]
    reason: str | None = Field(default=None, max_length=500)


class PriorityIn(BaseModel):
    priority: Priority


class ItemIn(BaseModel):
    title: str = Field(max_length=200)

    _title = field_validator("title")(_text)


@router.post("/objectives/{objective_id}/status", response_model=ObjectiveOut)
def change_status(
    request: Request,
    objective_id: uuid.UUID,
    body: StatusIn,
    session: Annotated[CurrentSession, requires(Permission.OBJECTIVES_USE, csrf=True)],
    db: DB,
) -> ObjectiveOut:
    row, viewer, instant = _editable(request, db, session, objective_id)
    reason = " ".join(body.reason.split()) if body.reason else None
    check = policy.may_change_status(_current(db, row.id, None, "status"), body.status, reason)
    if not check.allowed:
        raise _refused(422, "objective_status_refused", check.reason or "Refusé.")
    _event(db, request, row, session.user_id, instant, "status", body.status, reason)
    db.flush()
    return _out(db, [row], viewer)[0]


@router.post("/objectives/{objective_id}/priority", response_model=ObjectiveOut)
def change_priority(
    request: Request,
    objective_id: uuid.UUID,
    body: PriorityIn,
    session: Annotated[CurrentSession, requires(Permission.OBJECTIVES_USE, csrf=True)],
    db: DB,
) -> ObjectiveOut:
    row, viewer, instant = _editable(request, db, session, objective_id)
    _event(db, request, row, session.user_id, instant, "priority", body.priority)
    db.flush()
    return _out(db, [row], viewer)[0]


@router.post("/objectives/{objective_id}/items", response_model=ObjectiveOut, status_code=201)
def add_item(
    request: Request,
    objective_id: uuid.UUID,
    body: ItemIn,
    session: Annotated[CurrentSession, requires(Permission.OBJECTIVES_USE, csrf=True)],
    db: DB,
) -> ObjectiveOut:
    row, viewer, instant = _editable(request, db, session, objective_id)
    db.add(
        ObjectiveItem(
            objective_id=row.id, title=body.title, created_by=session.user_id, created_at=instant
        )
    )
    db.flush()
    return _out(db, [row], viewer)[0]


@router.post("/objectives/items/{item_id}/status", response_model=ObjectiveOut)
def change_item_status(
    request: Request,
    item_id: uuid.UUID,
    body: StatusIn,
    session: Annotated[CurrentSession, requires(Permission.OBJECTIVES_USE, csrf=True)],
    db: DB,
) -> ObjectiveOut:
    item = db.get(ObjectiveItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    row, viewer, instant = _editable(request, db, session, item.objective_id)
    reason = " ".join(body.reason.split()) if body.reason else None
    check = policy.may_change_status(_current(db, row.id, item.id, "status"), body.status, reason)
    if not check.allowed:
        raise _refused(422, "objective_status_refused", check.reason or "Refusé.")
    _event(db, request, row, session.user_id, instant, "status", body.status, reason, item.id)
    db.flush()
    return _out(db, [row], viewer)[0]
