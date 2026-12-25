"""Patrimoine : routes (SPEC §6.E, RG-14, lot 4).

- `GET /api/assets` : la finance, le Président et les fondateurs voient tout ; un responsable de
  pôle, les biens de ses pôles ; chacun, les biens qui lui sont attribués ou qu'il a déclarés.
- `POST /api/assets` : enregistrer un bien, selon le réglage `asset_managers` (policies.assets).
  Un achat crée sa dépense dans la même transaction (RG-14) ; elle suit le circuit 5.3 et le bien
  est confirmé quand elle est approuvée. Un apport en nature se rattache à son mouvement de capital.
- `POST /api/assets/{id}/state` : changer l'état (pourquoi pour hors service et vendu ; vendu est
  définitif) ; `POST /api/assets/{id}/assignee` : changer l'attributaire ;
  `POST /api/assets/{id}/confirm` : confirmer un don déclaré.
Tout est en ajout seul et audité ; les justificatifs restent ceux de leur auteur (#21).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from jini.assets.models import Asset, AssetAssignment, AssetConfirmation, AssetFile, AssetState
from jini.audit.journal import Category, Context, record_event
from jini.capital.models import CapitalMovement
from jini.capital.service import current_status, holders
from jini.capital.service import events_of as movement_events
from jini.company_settings.service import current
from jini.dates import AcquiredDate, local_day
from jini.db.session import db_session
from jini.expense_requests.service import find_visible, state_of
from jini.expense_requests.service import lock as lock_request
from jini.expenses.models import Expense, ExpenseCategory, ExpenseFile
from jini.expenses.routes import ExpenseIn, after_submit, create_expense
from jini.expenses.service import as_policy, circuits_for, events_of, threshold
from jini.files.models import StoredFile
from jini.files.routes import FileList, LinkOut, attached, issue_link, serve, take_link
from jini.http.file_response import VerifiedFileResponse
from jini.identity.models import FunctionAssignment, User
from jini.identity.permissions import Permission, requires, session_roles
from jini.identity.roles import Capacity, Function
from jini.identity.sessions import CurrentSession, now
from jini.organisation.models import Department, PersonProfile
from jini.policies import assets as policy
from jini.policies import expenses as expense_policy
from jini.statutes.service import objection_terms

router = APIRouter(tags=["assets"])
DB = Annotated[Session, Depends(db_session, scope="function")]
NOT_FOUND = {"code": "asset_not_found", "message": "Bien introuvable."}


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


def _actor(db: Session, session: CurrentSession, at: datetime) -> policy.Actor:
    user_id = session.user_id
    restricted = session_roles(db, session, at)
    if not restricted.functions and not restricted.capacities:
        # Sans rôle, ou rôle sensible sans passkey : le périmètre d'un employé (audit E1).
        return policy.Actor(user_id, central=False, heads=frozenset())
    role_holders = holders(db, at)
    heads = frozenset(
        d
        for d in db.scalars(
            select(FunctionAssignment.department_id).where(
                FunctionAssignment.user_id == user_id,
                FunctionAssignment.function == Function.DEPARTMENT_HEAD.value,
                FunctionAssignment.department_id.is_not(None),
                FunctionAssignment.started_at <= at,
                or_(FunctionAssignment.ended_at.is_(None), FunctionAssignment.ended_at > at),
            )
        )
        if d is not None
    )
    if heads and Function.DEPARTMENT_HEAD not in restricted.functions:
        heads = frozenset()
    return policy.Actor(
        user_id, central=user_id in role_holders.presidents | role_holders.finance, heads=heads
    )


def _mode(request: Request, db: Session) -> str:
    return str(current(request, db).asset_managers)


def may_declare_for(
    request: Request,
    db: Session,
    session: CurrentSession,
    department_id: uuid.UUID,
    at: datetime,
) -> bool:
    return policy.may_declare(_mode(request, db), _actor(db, session, at), department_id).allowed


class AssetOut(BaseModel):
    id: uuid.UUID
    name: str
    category: str
    department: str | None
    origin: str
    value_xaf: Decimal
    acquired_on: date
    rationale: str
    state: str
    assignee: str | None
    mine: bool
    status: str
    files: int
    can_manage: bool
    can_confirm: bool


class Option(BaseModel):
    id: uuid.UUID
    name: str


class AssetView(BaseModel):
    assets: list[AssetOut]
    mode: str
    can_declare: bool
    departments: list[Option]
    people: list[Option]
    expense_categories: list[Option]
    in_kind_movements: list[Option]


def _states(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, AssetState]:
    found: dict[uuid.UUID, AssetState] = {}
    if ids:
        for row in db.scalars(
            select(AssetState).where(AssetState.asset_id.in_(ids)).order_by(AssetState.seq)
        ):
            found[row.asset_id] = row
    return found


def _assignees(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID | None]:
    found: dict[uuid.UUID, uuid.UUID | None] = {}
    if ids:
        for row in db.scalars(
            select(AssetAssignment)
            .where(AssetAssignment.asset_id.in_(ids))
            .order_by(AssetAssignment.seq)
        ):
            found[row.asset_id] = row.user_id
    return found


def _statuses(
    request: Request, db: Session, rows: list[Asset], at: datetime
) -> dict[uuid.UUID, str]:
    expense_ids = [r.expense_id for r in rows if r.expense_id]
    movement_ids = [r.capital_movement_id for r in rows if r.capital_movement_id]
    expense_states: dict[uuid.UUID, str] = {}
    if expense_ids:
        limit = threshold(current(request, db))
        events = events_of(db, expense_ids)
        expenses = db.scalars(select(Expense).where(Expense.id.in_(expense_ids))).all()
        circuits = circuits_for(db, {e.department_id for e in expenses}, at)
        for expense in expenses:
            expense_states[expense.id] = expense_policy.status(
                as_policy(expense, events[expense.id]),
                circuits[expense.department_id],
                limit,
            ).value
    movement_states: dict[uuid.UUID, str] = {}
    if movement_ids:
        period = objection_terms(db, request.app.state.settings)
        events_m = movement_events(db, movement_ids)
        for movement in db.scalars(
            select(CapitalMovement).where(CapitalMovement.id.in_(movement_ids))
        ):
            movement_states[movement.id] = current_status(
                movement, events_m[movement.id], at, period
            ).value
    confirmed = set(
        db.scalars(
            select(AssetConfirmation.asset_id).where(
                AssetConfirmation.asset_id.in_([r.id for r in rows])
            )
        )
    )
    role_holders = holders(db, at)
    central = role_holders.presidents | role_holders.finance
    return {
        r.id: policy.status(
            r.origin,
            expense=expense_states.get(r.expense_id) if r.expense_id else None,
            movement=movement_states.get(r.capital_movement_id) if r.capital_movement_id else None,
            confirmed=r.id in confirmed,
            declared_by_manager=r.declared_by in central,
        ).value
        for r in rows
    }


def _names(db: Session) -> dict[uuid.UUID, str]:
    return {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
        )
    }


def _visible_rows(
    db: Session, session: CurrentSession, actor: policy.Actor, at: datetime
) -> list[Asset]:
    roles = session_roles(db, session, at)
    everything = actor.central or Capacity.FOUNDER in roles.capacities
    rows = list(db.scalars(select(Asset).order_by(Asset.acquired_on.desc(), Asset.name)))
    if everything:
        return rows
    assignees = _assignees(db, [r.id for r in rows])
    return [
        r
        for r in rows
        if r.declared_by == session.user_id
        or (r.department_id is not None and r.department_id in actor.heads)
        or assignees.get(r.id) == session.user_id
    ]


def _out(
    request: Request, db: Session, session: CurrentSession, rows: list[Asset], at: datetime
) -> list[AssetOut]:
    actor = _actor(db, session, at)
    mode = _mode(request, db)
    states = _states(db, [r.id for r in rows])
    assignees = _assignees(db, [r.id for r in rows])
    statuses = _statuses(request, db, rows, at)
    names = _names(db)
    departments = {d.id: d.name for d in db.scalars(select(Department))}
    files: dict[uuid.UUID, int] = {}
    for asset_id in db.scalars(
        select(AssetFile.asset_id).where(AssetFile.asset_id.in_([r.id for r in rows]))
    ):
        files[asset_id] = files.get(asset_id, 0) + 1
    result = []
    for r in rows:
        assignee = assignees.get(r.id)
        current_status_ = policy.AssetStatus(statuses[r.id])
        result.append(
            AssetOut(
                id=r.id,
                name=r.name,
                category=r.category,
                department=departments.get(r.department_id) if r.department_id else None,
                origin=r.origin,
                value_xaf=r.value_xaf,
                acquired_on=r.acquired_on,
                rationale=r.rationale,
                state=states[r.id].state if r.id in states else "new",
                assignee=names.get(assignee) if assignee else None,
                mine=assignee == session.user_id,
                status=current_status_.value,
                files=files.get(r.id, 0),
                can_manage=policy.may_manage(mode, actor, r.department_id).allowed
                and current_status_ is not policy.AssetStatus.CANCELLED,
                can_confirm=policy.may_confirm(
                    actor, r.declared_by, r.origin, current_status_
                ).allowed,
            )
        )
    return result


@router.get("/assets", response_model=AssetView)
def assets(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.ASSETS_USE)],
    db: DB,
) -> AssetView:
    instant = now(request)
    actor = _actor(db, session, instant)
    mode = _mode(request, db)
    rows = _visible_rows(db, session, actor, instant)
    can_declare = actor.central or (bool(actor.heads) and mode != "finance_president")
    can_declare = can_declare or mode == "everyone_declares"
    departments = list(db.scalars(select(Department).where(Department.active.is_(True))))
    if not actor.central and mode != "everyone_declares":
        departments = [d for d in departments if d.id in actor.heads]
    linked = select(Asset.capital_movement_id).where(Asset.capital_movement_id.is_not(None))
    movements = (
        list(
            db.scalars(
                select(CapitalMovement).where(
                    CapitalMovement.type == "in_kind_contribution",
                    CapitalMovement.id.not_in(linked),
                )
            )
        )
        if actor.central
        else []
    )
    names = _names(db)
    active_users = set(db.scalars(select(User.id).where(User.status == "active")))
    return AssetView(
        assets=_out(request, db, session, rows, instant),
        mode=mode,
        can_declare=can_declare,
        departments=[Option(id=d.id, name=d.name) for d in departments],
        people=sorted(
            (Option(id=uid, name=n) for uid, n in names.items() if uid in active_users),
            key=lambda o: o.name,
        )
        if can_declare
        else [],
        expense_categories=[
            Option(id=c.id, name=c.name)
            for c in db.scalars(select(ExpenseCategory).order_by(ExpenseCategory.name))
        ]
        if can_declare
        else [],
        in_kind_movements=[
            Option(id=m.id, name=f"{m.occurred_on} · {m.rationale}") for m in movements
        ],
    )


class AssetIn(BaseModel):
    name: str = Field(max_length=120)
    category: str = Field(max_length=60)
    department_id: uuid.UUID | None = None
    origin: Literal["purchase", "donation", "in_kind_contribution"]
    acquired_on: AcquiredDate
    rationale: str = Field(max_length=500)
    state: Literal["new", "good", "needs_repair"] = "new"
    assignee_id: uuid.UUID | None = None
    file_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    # Don : valeur estimée.
    value: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=0)
    # Achat : la dépense créée avec le bien (RG-14).
    expense_category_id: uuid.UUID | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    currency: Literal["XAF", "EUR"] = "XAF"
    paid_by: Literal["company", "employee"] = "company"
    # Achat déjà fait par une demande de dépense clôturée (ADR-0066) : sa dépense, sa valeur et ses
    # justificatifs, sans rien ressaisir ni compter deux fois.
    request_id: uuid.UUID | None = None
    # Apport en nature : le mouvement de capital.
    capital_movement_id: uuid.UUID | None = None

    _texts = field_validator("name", "category", "rationale")(_text)

    @model_validator(mode="after")
    def _shape(self) -> "AssetIn":
        if self.request_id is not None:
            if self.origin != "purchase" or self.department_id is None:
                raise ValueError("une demande de dépense désigne un achat, dans son pôle")
            return self
        if self.origin == "purchase" and (
            self.amount is None or self.expense_category_id is None or self.department_id is None
        ):
            raise ValueError("un achat porte son montant, sa catégorie de dépense et son pôle")
        if self.origin == "donation" and self.value is None:
            raise ValueError("un don porte sa valeur estimée")
        if self.origin == "in_kind_contribution" and self.capital_movement_id is None:
            raise ValueError("un apport en nature désigne son mouvement de capital")
        return self


class AssetCreated(BaseModel):
    id: uuid.UUID
    status: str
    expense_id: uuid.UUID | None


def _from_request(
    request: Request,
    db: Session,
    session: CurrentSession,
    request_id: uuid.UUID,
    department_id: uuid.UUID | None,
) -> tuple[Expense, Decimal, list[uuid.UUID]]:
    """Dépense, valeur payée et justificatifs d'une demande clôturée, pour une seule fiche."""
    # Les justificatifs suivent la fiche : seulement depuis une demande que cette personne voit, et
    # pour le pôle dont elle vient de recevoir le droit de déclarer.
    row = find_visible(db, session, request_id, now(request))
    if row is None or row.department_id != department_id:
        raise _refused(404, "expense_request_not_found", "Demande introuvable.")
    lock_request(db, row.id)
    state = state_of(db, row, now(request), current(request, db))
    paid = [item for item in state.linked if item.settled == "paid"]
    if not state.policy.closed or not paid:
        raise _refused(409, "expense_request_open", "La demande n'est pas clôturée.")
    expense_ids = [item.row.id for item in paid]
    if db.scalar(select(Asset.id).where(Asset.expense_id.in_(expense_ids))) is not None:
        raise _refused(409, "expense_request_linked", "Cet achat a déjà sa fiche.")
    files = db.scalars(
        select(ExpenseFile.file_id).where(ExpenseFile.expense_id.in_(expense_ids)).distinct()
    )
    return paid[0].row, state.policy.paid_xaf, list(files)


@router.post("/assets", response_model=AssetCreated, status_code=201)
def declare(
    request: Request,
    body: AssetIn,
    session: Annotated[CurrentSession, requires(Permission.ASSETS_USE, csrf=True)],
    db: DB,
) -> AssetCreated:
    instant = now(request)
    actor = _actor(db, session, instant)
    mode = _mode(request, db)
    allowed = policy.may_declare(mode, actor, body.department_id)
    if not allowed.allowed:
        raise _refused(403, "asset_declare_refused", allowed.reason or "Refusé.")
    if body.acquired_on > local_day(instant):
        raise _refused(422, "asset_in_future", "Un bien ne peut pas être daté du futur.")
    if body.department_id is not None and db.get(Department, body.department_id) is None:
        raise _refused(422, "department_not_found", "Pôle introuvable.")
    if body.assignee_id is not None:
        person = db.get(User, body.assignee_id)
        if person is None or person.status != "active":
            raise _refused(422, "person_not_found", "Attributaire introuvable.")
    file_ids = list(dict.fromkeys(body.file_ids))
    owned = set(
        db.scalars(
            select(StoredFile.id).where(
                StoredFile.id.in_(file_ids), StoredFile.uploaded_by == session.user_id
            )
        )
    )
    if owned != set(file_ids):
        raise _refused(422, "file_not_found", "Justificatif introuvable.")
    expense: Expense | None = None
    value = body.value or Decimal(0)
    bought: Expense | None = None
    if body.request_id is not None:
        bought, value, receipts = _from_request(
            request, db, session, body.request_id, body.department_id
        )
        file_ids += [f for f in receipts if f not in file_ids]
    elif (
        body.origin == "purchase"
        and body.amount
        and body.expense_category_id
        and body.department_id
    ):
        expense = create_expense(
            request,
            db,
            session,
            ExpenseIn(
                department_id=body.department_id,
                category_id=body.expense_category_id,
                amount=body.amount,
                currency=body.currency,
                spent_on=body.acquired_on,
                description=f"Achat : {body.name}",
                rationale=body.rationale,
                paid_by=body.paid_by,
                file_ids=file_ids,
            ),
        )
        value = expense.amount_xaf
    if body.origin == "in_kind_contribution":
        if not actor.central:
            raise _refused(403, "asset_declare_refused", "La finance rattache un apport.")
        movement = db.get(CapitalMovement, body.capital_movement_id)
        if movement is None or movement.type != "in_kind_contribution":
            raise _refused(422, "movement_not_found", "Apport en nature introuvable.")
        if db.scalar(select(Asset.id).where(Asset.capital_movement_id == movement.id)):
            raise _refused(409, "movement_linked", "Cet apport a déjà sa fiche.")
        value = movement.amount_xaf
    source = expense or bought
    row = Asset(
        name=body.name,
        category=body.category,
        department_id=body.department_id,
        origin=body.origin,
        value_xaf=value,
        acquired_on=body.acquired_on,
        rationale=body.rationale,
        expense_id=source.id if source else None,
        capital_movement_id=body.capital_movement_id
        if body.origin == "in_kind_contribution"
        else None,
        declared_by=session.user_id,
        declared_at=instant,
    )
    db.add(row)
    db.flush()
    db.add(
        AssetState(asset_id=row.id, state=body.state, actor_id=session.user_id, occurred_at=instant)
    )
    if body.assignee_id is not None:
        db.add(
            AssetAssignment(
                asset_id=row.id,
                user_id=body.assignee_id,
                actor_id=session.user_id,
                occurred_at=instant,
            )
        )
    for file_id in file_ids:
        db.add(AssetFile(asset_id=row.id, file_id=file_id))
    record_event(
        db,
        category=Category.BUSINESS,
        action="asset.declared",
        actor_id=session.user_id,
        resource_type="asset",
        resource_id=row.id,
        occurred_at=instant,
        after={"origin": row.origin, "value_xaf": row.value_xaf, "expense_id": row.expense_id},
        rationale=row.rationale,
        context=_context(request),
    )
    db.commit()
    if expense is not None:
        after_submit(request, db, expense)
    status = _statuses(request, db, [row], instant)[row.id]
    return AssetCreated(id=row.id, status=status, expense_id=row.expense_id)


def _locked(request: Request, db: Session, session: CurrentSession, asset_id: uuid.UUID) -> Asset:
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.asset.{asset_id}"},
    )
    row = db.get(Asset, asset_id)
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    instant = now(request)
    actor = _actor(db, session, instant)
    if row not in _visible_rows(db, session, actor, instant):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row


def _sees(request: Request, db: Session, session: CurrentSession, asset_id: uuid.UUID) -> bool:
    instant = now(request)
    rows = _visible_rows(db, session, _actor(db, session, instant), instant)
    return any(row.id == asset_id for row in rows)


class StateIn(BaseModel):
    state: Literal["new", "good", "needs_repair", "out_of_service", "sold"]
    reason: str | None = Field(default=None, max_length=500)


class AssigneeIn(BaseModel):
    assignee_id: uuid.UUID | None
    reason: str | None = Field(default=None, max_length=500)


def _managed(request: Request, db: Session, session: CurrentSession, row: Asset) -> datetime:
    instant = now(request)
    decision = policy.may_manage(
        _mode(request, db), _actor(db, session, instant), row.department_id
    )
    if not decision.allowed:
        raise _refused(403, "asset_manage_refused", decision.reason or "Refusé.")
    if _statuses(request, db, [row], instant)[row.id] == policy.AssetStatus.CANCELLED.value:
        raise _refused(409, "asset_cancelled", "Fiche annulée (achat refusé).")
    return instant


class FilesIn(BaseModel):
    file_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)


@router.post("/assets/{asset_id}/files", response_model=AssetOut)
def add_files(
    request: Request,
    asset_id: uuid.UUID,
    body: FilesIn,
    session: Annotated[CurrentSession, requires(Permission.ASSETS_USE, csrf=True)],
    db: DB,
) -> AssetOut:
    """Justificatif ajouté après coup (facture, photo) : par qui gère le bien, avec ses fichiers."""
    row = _locked(request, db, session, asset_id)
    instant = _managed(request, db, session, row)
    wanted = set(body.file_ids) - set(
        db.scalars(select(AssetFile.file_id).where(AssetFile.asset_id == row.id))
    )
    owned = set(
        db.scalars(
            select(StoredFile.id).where(
                StoredFile.id.in_(wanted), StoredFile.uploaded_by == session.user_id
            )
        )
    )
    if owned != wanted:
        raise _refused(422, "file_not_found", "Justificatif introuvable.")
    for file_id in wanted:
        db.add(AssetFile(asset_id=row.id, file_id=file_id))
    record_event(
        db,
        category=Category.BUSINESS,
        action="asset.files_added",
        actor_id=session.user_id,
        resource_type="asset",
        resource_id=row.id,
        occurred_at=instant,
        after={"files": len(wanted)},
        context=_context(request),
    )
    db.flush()
    return _out(request, db, session, [row], instant)[0]


@router.get("/assets/{asset_id}/files", response_model=FileList)
def asset_files(
    request: Request,
    asset_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.ASSETS_USE)],
    db: DB,
) -> FileList:
    """Justificatifs de la fiche, pour qui voit la fiche."""
    if not _sees(request, db, session, asset_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return attached(db, select(AssetFile.file_id).where(AssetFile.asset_id == asset_id))


@router.post("/assets/{asset_id}/files/{file_id}/link", response_model=LinkOut)
def asset_file_link(
    request: Request,
    asset_id: uuid.UUID,
    file_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.ASSETS_USE, csrf=True)],
    db: DB,
) -> LinkOut:
    joined = db.scalar(
        select(AssetFile.id).where(AssetFile.asset_id == asset_id, AssetFile.file_id == file_id)
    )
    if joined is None or not _sees(request, db, session, asset_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return issue_link(request, db, session.user_id, file_id, "/api/assets/files/download")


@router.get("/assets/files/download/{token}", response_class=VerifiedFileResponse)
def asset_file_download(
    request: Request,
    token: str,
    session: Annotated[CurrentSession, requires(Permission.ASSETS_USE)],
    db: DB,
) -> VerifiedFileResponse:
    """Le périmètre est revérifié ici : un droit retiré depuis la création du lien suffit à fermer
    l'accès."""
    link = take_link(request, db, session.user_id, token)
    owners = db.scalars(select(AssetFile.asset_id).where(AssetFile.file_id == link.file_id))
    row = db.get(StoredFile, link.file_id)
    if row is None or not any(_sees(request, db, session, owner) for owner in owners):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return serve(request, db, session.user_id, link, row)


@router.post("/assets/{asset_id}/state", response_model=AssetOut)
def change_state(
    request: Request,
    asset_id: uuid.UUID,
    body: StateIn,
    session: Annotated[CurrentSession, requires(Permission.ASSETS_USE, csrf=True)],
    db: DB,
) -> AssetOut:
    row = _locked(request, db, session, asset_id)
    instant = _managed(request, db, session, row)
    latest = _states(db, [row.id]).get(row.id)
    reason = " ".join(body.reason.split()) if body.reason else None
    check = policy.may_change_state(latest.state if latest else "new", body.state, reason)
    if not check.allowed:
        raise _refused(422, "asset_state_refused", check.reason or "Refusé.")
    db.add(
        AssetState(
            asset_id=row.id,
            state=body.state,
            reason=reason,
            actor_id=session.user_id,
            occurred_at=instant,
        )
    )
    record_event(
        db,
        category=Category.BUSINESS,
        action="asset.state_changed",
        actor_id=session.user_id,
        resource_type="asset",
        resource_id=row.id,
        occurred_at=instant,
        after={"state": body.state},
        rationale=reason,
        context=_context(request),
    )
    db.flush()
    return _out(request, db, session, [row], instant)[0]


@router.post("/assets/{asset_id}/assignee", response_model=AssetOut)
def change_assignee(
    request: Request,
    asset_id: uuid.UUID,
    body: AssigneeIn,
    session: Annotated[CurrentSession, requires(Permission.ASSETS_USE, csrf=True)],
    db: DB,
) -> AssetOut:
    row = _locked(request, db, session, asset_id)
    instant = _managed(request, db, session, row)
    if body.assignee_id is not None:
        person = db.get(User, body.assignee_id)
        if person is None or person.status != "active":
            raise _refused(422, "person_not_found", "Attributaire introuvable.")
    db.add(
        AssetAssignment(
            asset_id=row.id,
            user_id=body.assignee_id,
            reason=body.reason,
            actor_id=session.user_id,
            occurred_at=instant,
        )
    )
    record_event(
        db,
        category=Category.BUSINESS,
        action="asset.assigned",
        actor_id=session.user_id,
        resource_type="asset",
        resource_id=row.id,
        occurred_at=instant,
        after={"assignee_id": body.assignee_id},
        context=_context(request),
    )
    db.flush()
    return _out(request, db, session, [row], instant)[0]


@router.post("/assets/{asset_id}/confirm", response_model=AssetOut)
def confirm(
    request: Request,
    asset_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.ASSETS_USE, csrf=True)],
    db: DB,
) -> AssetOut:
    row = _locked(request, db, session, asset_id)
    instant = now(request)
    status = policy.AssetStatus(_statuses(request, db, [row], instant)[row.id])
    check = policy.may_confirm(_actor(db, session, instant), row.declared_by, row.origin, status)
    if not check.allowed:
        raise _refused(403, "asset_confirm_refused", check.reason or "Refusé.")
    db.add(AssetConfirmation(asset_id=row.id, confirmed_by=session.user_id, confirmed_at=instant))
    record_event(
        db,
        category=Category.BUSINESS,
        action="asset.confirmed",
        actor_id=session.user_id,
        resource_type="asset",
        resource_id=row.id,
        occurred_at=instant,
        context=_context(request),
    )
    db.flush()
    return _out(request, db, session, [row], instant)[0]


def assigned_to(db: Session, user_id: uuid.UUID) -> list[str]:
    """Biens attribués à la personne (liste du départ, #24)."""
    rows = list(db.scalars(select(Asset)))
    assignees = _assignees(db, [r.id for r in rows])
    return [r.name for r in rows if assignees.get(r.id) == user_id]
