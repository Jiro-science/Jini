"""Pôles, annuaire et organigramme (ticket #20, SPEC §6.A).

- Pôles : le Président crée, renomme, désactive et réactive ; jamais de suppression. Chaque
  modification est inscrite au journal d'audit avec son « pourquoi ».
- Annuaire : chacun le consulte. Seuls le prénom, le nom, les fonctions en cours, leur pôle et
  la photo choisie sont renvoyés (jamais l'adresse mail, les qualités ni les données de paie) ;
  l'organigramme est construit par l'interface à partir de l'annuaire et des pôles.
"""

import re
import unicodedata
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.db.session import db_session
from jini.entries import EntryModel
from jini.identity.models import FunctionAssignment, User
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.organisation.models import Department, PersonProfile
from jini.organisation.photos import current_photos

router = APIRouter(tags=["organisation"])
DB = Annotated[Session, Depends(db_session, scope="function")]

NAME_TAKEN = {"code": "department_name_taken", "message": "Un pôle actif porte déjà ce nom."}
IN_USE = {
    "code": "department_in_use",
    "message": "Des fonctions en cours sont rattachées à ce pôle : désactivation impossible.",
}
NOT_FOUND = "Pôle introuvable."


def slug(name: str) -> str:
    """Code stable d'un nom : minuscules sans accents, tirets (accepté par le journal d'audit)."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    code = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:32].strip("-")
    return code or "pole"


class DepartmentOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    active: bool


def _clean_name(value: str) -> str:
    value = " ".join(value.split())
    if len(value) < 2:
        raise ValueError("nom trop court")
    return value


class DepartmentCreate(EntryModel):
    name: str = Field(max_length=80)
    rationale: str = Field(min_length=3, max_length=500)

    _name = field_validator("name")(_clean_name)


class DepartmentUpdate(EntryModel):
    name: str | None = Field(default=None, max_length=80)
    active: bool | None = None
    rationale: str = Field(min_length=3, max_length=500)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _clean_name(value)


def _out(department: Department) -> DepartmentOut:
    return DepartmentOut(
        id=department.id, code=department.code, name=department.name, active=department.active
    )


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _name_taken(db: Session, name: str, except_id: uuid.UUID | None = None) -> bool:
    query = select(Department.id).where(
        Department.active, func.lower(Department.name) == name.lower()
    )
    if except_id is not None:
        query = query.where(Department.id != except_id)
    return db.scalar(query) is not None


def unique_code(db: Session, name: str) -> str:
    base, suffix = slug(name), 1
    code = base
    while db.scalar(select(Department.id).where(Department.code == code)) is not None:
        suffix += 1
        code = f"{base[:28]}-{suffix}"
    return code


class DepartmentList(BaseModel):
    departments: list[DepartmentOut]


@router.get("/departments", response_model=DepartmentList)
def list_departments(
    _session: Annotated[CurrentSession, requires(Permission.DIRECTORY_READ)], db: DB
) -> DepartmentList:
    departments = db.scalars(select(Department).order_by(Department.name))
    return DepartmentList(departments=[_out(d) for d in departments])


@router.post("/departments", response_model=DepartmentOut, status_code=201)
def create_department(
    request: Request,
    body: DepartmentCreate,
    session: Annotated[CurrentSession, requires(Permission.DEPARTMENTS_MANAGE, csrf=True)],
    db: DB,
) -> DepartmentOut:
    if _name_taken(db, body.name):
        raise HTTPException(status_code=409, detail=NAME_TAKEN)
    instant = now(request)
    department = Department(
        code=unique_code(db, body.name),
        name=body.name,
        active=True,
        created_at=instant,
        updated_at=instant,
    )
    db.add(department)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="department.created",
        actor_id=session.user_id,
        resource_type="department",
        resource_id=department.id,
        occurred_at=instant,
        after={"code": department.code, "name": slug(department.name), "active": True},
        rationale=body.rationale,
        context=_context(request),
    )
    return _out(department)


@router.patch("/departments/{department_id}", response_model=DepartmentOut)
def update_department(
    request: Request,
    department_id: uuid.UUID,
    body: DepartmentUpdate,
    session: Annotated[CurrentSession, requires(Permission.DEPARTMENTS_MANAGE, csrf=True)],
    db: DB,
) -> DepartmentOut:
    department = db.get(Department, department_id, with_for_update=True)
    if department is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    instant = now(request)
    before: dict[str, str | bool] = {}
    after: dict[str, str | bool] = {}
    new_name = body.name if body.name is not None else department.name
    becomes_active = body.active if body.active is not None else department.active
    if becomes_active and _name_taken(db, new_name, except_id=department.id):
        raise HTTPException(status_code=409, detail=NAME_TAKEN)
    if body.active is False and department.active and _in_use(db, department.id, instant):
        raise HTTPException(status_code=409, detail=IN_USE)
    if body.name is not None and body.name != department.name:
        before["name"], after["name"] = slug(department.name), slug(body.name)
        department.name = body.name
    if body.active is not None and body.active != department.active:
        before["active"], after["active"] = department.active, body.active
        department.active = body.active
    if not after:
        return _out(department)
    department.updated_at = instant
    action = "department.renamed" if "name" in after else "department.status_changed"
    if "name" in after and "active" in after:
        action = "department.updated"
    record_event(
        db,
        category=Category.BUSINESS,
        action=action,
        actor_id=session.user_id,
        resource_type="department",
        resource_id=department.id,
        occurred_at=instant,
        before=before,
        after=after,
        rationale=body.rationale,
        context=_context(request),
    )
    return _out(department)


def _current(instant: datetime) -> ColumnElement[bool]:
    return and_(
        FunctionAssignment.started_at <= instant,
        or_(FunctionAssignment.ended_at.is_(None), FunctionAssignment.ended_at > instant),
    )


def _in_use(db: Session, department_id: uuid.UUID, instant: datetime) -> bool:
    return (
        db.scalar(
            select(FunctionAssignment.id).where(
                FunctionAssignment.department_id == department_id, _current(instant)
            )
        )
        is not None
    )


class DirectoryFunction(BaseModel):
    function: str
    department_id: uuid.UUID | None


class DirectoryEntry(BaseModel):
    """Seuls champs exposés par l'annuaire (réponse filtrée, sécurité n°5)."""

    user_id: uuid.UUID
    given_name: str
    family_name: str
    functions: list[DirectoryFunction]
    # Choix de photo en cours (change avec la photo) ; None : initiales.
    photo: uuid.UUID | None


class Directory(BaseModel):
    people: list[DirectoryEntry]


@router.get("/directory", response_model=Directory)
def directory(
    request: Request,
    _session: Annotated[CurrentSession, requires(Permission.DIRECTORY_READ)],
    db: DB,
) -> Directory:
    instant = now(request)
    people = db.execute(
        select(PersonProfile)
        .join(User, User.id == PersonProfile.user_id)
        .where(User.status == "active")
        .order_by(PersonProfile.family_name, PersonProfile.given_name)
    ).scalars()
    profiles = list(people)
    photos = current_photos(db, [p.user_id for p in profiles])
    entries = {
        p.user_id: DirectoryEntry(
            user_id=p.user_id,
            given_name=p.given_name,
            family_name=p.family_name,
            functions=[],
            photo=photos[p.user_id].id if p.user_id in photos else None,
        )
        for p in profiles
    }
    assignments = db.scalars(
        select(FunctionAssignment)
        .where(FunctionAssignment.user_id.in_(list(entries)), _current(instant))
        .order_by(FunctionAssignment.started_at)
    )
    for assignment in assignments:
        entries[assignment.user_id].functions.append(
            DirectoryFunction(function=assignment.function, department_id=assignment.department_id)
        )
    return Directory(people=list(entries.values()))
