"""Partenaires : routes (SPEC §6.I, #167).

- `GET /api/partners` : les fiches que la personne voit (policies.partners), et pour la
  direction de quoi en créer une ;
- `GET /api/partners/{id}` : la fiche, son historique et ses commentaires ;
- `POST /api/partners` : la direction crée une fiche ;
- `POST /api/partners/{id}/status` : le référent change le statut, avec un pourquoi ;
- `POST /api/partners/{id}/comments` : toute personne qui voit la fiche commente.
`signed` ne vient que de la signature (`signatures`, `partners.service.on_sealed`).

Menaces : voir une fiche hors de son pôle (404, comme une fiche inconnue) ; changer le statut
sans être le référent ou choisir `signed` à la main (refusé par la règle et par la base) ;
désigner un référent qui ne verrait pas la fiche (refusé). Tables en ajout seul ; le journal
d'audit ne porte que des identifiants.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.db.locks import one_at_a_time
from jini.db.session import db_session
from jini.entries import EntryModel
from jini.identity.models import User
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.organisation.models import Department, PersonProfile
from jini.partners import service
from jini.partners.models import (
    Partner,
    PartnerComment,
    PartnerDepartment,
    PartnerSignature,
    PartnerStatusChange,
)
from jini.policies import partners as policy

router = APIRouter(tags=["partners"])
DB = Annotated[Session, Depends(db_session, scope="function")]
Reader = Annotated[CurrentSession, requires(Permission.PARTNERS_USE)]
Writer = Annotated[CurrentSession, requires(Permission.PARTNERS_USE, csrf=True)]
NOT_FOUND = {"code": "partner_not_found", "message": "Partenaire introuvable."}
Status = Literal["targeted", "in_discussion", "to_sign", "signed", "ended"]


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _names(db: Session) -> dict[uuid.UUID, str]:
    return {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
        )
    }


def _department_names(db: Session) -> dict[uuid.UUID, str]:
    return {d: name for d, name in db.execute(select(Department.id, Department.name))}


# --- Modèles ---


class Option(BaseModel):
    id: uuid.UUID
    name: str


class PartnerLine(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    departments: list[str]
    referent: str
    updated_at: datetime


class PartnerList(BaseModel):
    partners: list[PartnerLine]
    can_create: bool
    departments: list[Option]
    people: list[Option]


class HistoryOut(BaseModel):
    status: str
    reason: str
    by: str | None  # None : la signature électronique
    at: datetime


class CommentOut(BaseModel):
    author: str
    body: str
    at: datetime


class PartnerOut(BaseModel):
    id: uuid.UUID
    name: str
    contact: str | None
    reason: str
    status: str
    departments: list[str]
    referent: str
    history: list[HistoryOut]
    comments: list[CommentOut]
    next_statuses: list[str]
    can_send_for_signature: bool
    signature_requests: int


class PartnerIn(EntryModel):
    name: str = Field(min_length=2, max_length=160)
    contact: str | None = Field(default=None, max_length=300)
    reason: str = Field(min_length=3, max_length=2000)
    department_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    referent_id: uuid.UUID
    status: Literal["targeted", "in_discussion"] = "targeted"


class StatusIn(EntryModel):
    status: Status
    reason: str = Field(min_length=3, max_length=1000)


class CommentIn(EntryModel):
    body: str = Field(min_length=1, max_length=2000)


# --- Lecture ---


def _visible(
    db: Session, me: policy.Member, partner_id: uuid.UUID
) -> tuple[Partner, policy.Partner]:
    row = db.get(Partner, partner_id)
    current = service.as_policy(db, row) if row is not None else None
    if row is None or current is None or not policy.may_see(me, current):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row, current


@router.get("/partners", response_model=PartnerList)
def partners(request: Request, session: Reader, db: DB) -> PartnerList:
    at = now(request)
    me = service.member(db, session.user_id, at)
    rows = list(db.scalars(select(Partner).order_by(Partner.name)))
    ids = [r.id for r in rows]
    status, deps = service.statuses(db, ids), service.departments_of(db, ids)
    last = {
        partner_id: at
        for partner_id, at in db.execute(
            select(PartnerStatusChange.partner_id, PartnerStatusChange.changed_at)
            .where(PartnerStatusChange.partner_id.in_(ids))
            .order_by(PartnerStatusChange.seq)
        )
    }
    names, dep_names = _names(db), _department_names(db)
    lines = []
    for row in rows:
        current = policy.Partner(
            row.referent_id, deps.get(row.id, frozenset()), status.get(row.id, "targeted")
        )
        if not policy.may_see(me, current):
            continue
        lines.append(
            PartnerLine(
                id=row.id,
                name=row.name,
                status=current.status,
                departments=sorted(dep_names.get(d, "") for d in current.departments),
                referent=names.get(row.referent_id, "Ancien compte"),
                updated_at=last.get(row.id, row.created_at),
            )
        )
    creates = bool(me.roles & policy.DIRECTION)
    active = (
        {uid for uid in db.scalars(select(User.id).where(User.status == "active"))}
        if creates
        else set()
    )
    return PartnerList(
        partners=lines,
        can_create=creates,
        departments=[
            Option(id=d, name=n)
            for d, n in sorted(
                (
                    (d, n)
                    for d, n in db.execute(
                        select(Department.id, Department.name).where(Department.active)
                    )
                ),
                key=lambda item: item[1],
            )
        ]
        if creates
        else [],
        people=[
            Option(id=uid, name=name)
            for uid, name in sorted(names.items(), key=lambda item: item[1])
            if uid in active
        ],
    )


def _detail(db: Session, me: policy.Member, row: Partner, current: policy.Partner) -> PartnerOut:
    names, dep_names = _names(db), _department_names(db)
    history = [
        HistoryOut(
            status=h.status,
            reason=h.reason,
            by=names.get(h.actor_id, "Ancien compte") if h.actor_id else None,
            at=h.changed_at,
        )
        for h in db.scalars(
            select(PartnerStatusChange)
            .where(PartnerStatusChange.partner_id == row.id)
            .order_by(PartnerStatusChange.seq.desc())
        )
    ]
    comments = [
        CommentOut(author=names.get(c.author_id, "Ancien compte"), body=c.body, at=c.created_at)
        for c in db.scalars(
            select(PartnerComment)
            .where(PartnerComment.partner_id == row.id)
            .order_by(PartnerComment.created_at)
        )
    ]
    requests = db.scalar(
        select(func.count())
        .select_from(PartnerSignature)
        .where(PartnerSignature.partner_id == row.id)
    )
    return PartnerOut(
        id=row.id,
        name=row.name,
        contact=row.contact,
        reason=row.reason,
        status=current.status,
        departments=sorted(dep_names.get(d, "") for d in current.departments),
        referent=names.get(row.referent_id, "Ancien compte"),
        history=history,
        comments=comments,
        next_statuses=policy.next_statuses(me, current),
        can_send_for_signature=policy.may_send_for_signature(me, current).allowed,
        signature_requests=requests or 0,
    )


@router.get("/partners/{partner_id}", response_model=PartnerOut)
def partner(request: Request, partner_id: uuid.UUID, session: Reader, db: DB) -> PartnerOut:
    me = service.member(db, session.user_id, now(request))
    row, current = _visible(db, me, partner_id)
    return _detail(db, me, row, current)


# --- Gestes ---


@router.post("/partners", response_model=PartnerOut, status_code=201)
def create(request: Request, body: PartnerIn, session: Writer, db: DB) -> PartnerOut:
    at = now(request)
    me = service.member(db, session.user_id, at)
    departments = frozenset(body.department_ids)
    known = set(
        db.scalars(select(Department.id).where(Department.id.in_(departments), Department.active))
    )
    referent_user = db.get(User, body.referent_id)
    if known != departments or referent_user is None or referent_user.status != "active":
        raise _refused(422, "partner_unknown_reference", "Pôle ou référent inconnu.")
    decision = policy.may_create(me, service.member(db, body.referent_id, at), departments)
    if not decision.allowed:
        raise _refused(403, "partner_refused", decision.reason or "Refusé.")
    row = Partner(
        name=body.name.strip(),
        contact=(body.contact or "").strip() or None,
        reason=body.reason.strip(),
        referent_id=body.referent_id,
        created_by=session.user_id,
        created_at=at,
    )
    db.add(row)
    db.flush()
    for department_id in departments:
        db.add(PartnerDepartment(partner_id=row.id, department_id=department_id))
    db.add(
        PartnerStatusChange(
            partner_id=row.id,
            status=body.status,
            reason="Fiche créée",
            actor_id=session.user_id,
            changed_at=at,
        )
    )
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="partner.created",
        actor_id=session.user_id,
        resource_type="partner",
        resource_id=row.id,
        occurred_at=at,
        after={
            "referent_id": row.referent_id,
            "departments": len(departments),
            "status": body.status,
        },
        context=_context(request),
    )
    return _detail(db, me, row, service.as_policy(db, row))


@router.post("/partners/{partner_id}/status", response_model=PartnerOut)
def move(
    request: Request, partner_id: uuid.UUID, body: StatusIn, session: Writer, db: DB
) -> PartnerOut:
    at = now(request)
    me = service.member(db, session.user_id, at)
    one_at_a_time(db, "partner", partner_id)
    row, current = _visible(db, me, partner_id)
    decision = policy.may_move(me, current, body.status)
    if not decision.allowed:
        raise _refused(403, "partner_status_refused", decision.reason or "Refusé.")
    db.add(
        PartnerStatusChange(
            partner_id=row.id,
            status=body.status,
            reason=body.reason.strip(),
            actor_id=session.user_id,
            changed_at=at,
        )
    )
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="partner.status_changed",
        actor_id=session.user_id,
        resource_type="partner",
        resource_id=row.id,
        occurred_at=at,
        before={"status": current.status},
        after={"status": body.status},
        context=_context(request),
    )
    return _detail(db, me, row, service.as_policy(db, row))


@router.post("/partners/{partner_id}/comments", response_model=PartnerOut, status_code=201)
def comment(
    request: Request, partner_id: uuid.UUID, body: CommentIn, session: Writer, db: DB
) -> PartnerOut:
    at = now(request)
    me = service.member(db, session.user_id, at)
    row, current = _visible(db, me, partner_id)
    text = body.body.strip()
    if not text:
        raise _refused(422, "partner_comment_empty", "Le commentaire est vide.")
    db.add(PartnerComment(partner_id=row.id, author_id=session.user_id, body=text, created_at=at))
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="partner.commented",
        actor_id=session.user_id,
        resource_type="partner",
        resource_id=row.id,
        occurred_at=at,
        context=_context(request),
    )
    return _detail(db, me, row, current)
