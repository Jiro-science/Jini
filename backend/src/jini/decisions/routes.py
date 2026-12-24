"""Registre des décisions, version minimale (#17, ADR-0017, SPEC §5.2, §5.4).

- `GET /api/decisions` : fondateurs, Président et finance (l'associé extérieur ne le voit pas).
- `POST /api/decisions` : inscrire (Président : effet immédiat ; finance : effet à la
  confirmation du Président). Règles de `jini.policies.decisions`.
- `POST /api/decisions/{id}/confirm` : le Président, jamais l'auteur de l'inscription.
Effet possible : lever ou annuler un mouvement de capital suspendu (§5.2). Inscription et effet
sont chaînés (« capital ») et ancrés immédiatement. Actions sensibles : authentification récente.
"""

import logging
import uuid
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.circuit import as_policy as circuit_policy
from jini.capital.circuit import events_of as circuit_events
from jini.capital.circuit import locked
from jini.capital.circuit import record as circuit_record
from jini.capital.models import CapitalMovement
from jini.capital.notify import notify
from jini.capital.service import (
    CHAIN,
    as_policy,
    events_of,
    holders,
    record,
    shareholder_users,
)
from jini.dates import EntryDate, local_day
from jini.db.locks import one_at_a_time
from jini.db.session import db_session
from jini.decisions.models import (
    Decision,
    DecisionAppointment,
    DecisionConfirmation,
    DecisionEffect,
    DecisionLink,
    DecisionParticipant,
    DecisionRoleRight,
)
from jini.dividends.service import CIRCUIT as DIVIDENDS
from jini.files.models import StoredFile
from jini.identity.models import CapacityAssignment, FunctionAssignment, RoleRightChange, User
from jini.identity.permissions import Permission, requires, roles_of_many
from jini.identity.roles import Capacity, Function
from jini.identity.sessions import CurrentSession, now
from jini.integrity.anchoring import founder_emails, request_anchor
from jini.mail import JiniPath, MailSendError, NotificationAction, NotificationTitle
from jini.organisation.models import Department, PersonProfile
from jini.policies import decisions as decision_policy
from jini.policies import role_rights
from jini.policies.capital import EventKind, may_resolve
from jini.statutes.service import CIRCUIT as STATUTES
from jini.statutes.service import objection_terms

logger = logging.getLogger("jini.decisions")
router = APIRouter(tags=["decisions"])
DB = Annotated[Session, Depends(db_session, scope="function")]
DECISIONS_PATH = JiniPath("/decisions")
NOT_FOUND = {"code": "decision_not_found", "message": "Décision introuvable."}


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _clean(value: str) -> str:
    value = " ".join(value.split())
    if len(value) < 3:
        raise ValueError("texte trop court")
    return value


class AppointmentIn(BaseModel):
    kind: Literal["appoint", "end_function", "grant_capacity", "end_capacity"]
    person_id: uuid.UUID
    function: Function | None = None
    capacity: Capacity | None = None
    department_id: uuid.UUID | None = None


class AppointmentOut(BaseModel):
    kind: str
    person: str
    function: str | None
    capacity: str | None


class RightIn(BaseModel):
    """Droit accordé (`granted`) ou retiré à un rôle (porteur, 18/11/2026)."""

    role: str = Field(max_length=32)
    permission: str = Field(max_length=64)
    granted: bool


class RightOut(BaseModel):
    role: str
    permission: str
    granted: bool


class ParticipantIn(BaseModel):
    user_id: uuid.UUID | None = None
    name: str | None = Field(default=None, max_length=160)


class LinkIn(BaseModel):
    target_type: Literal["objective", "asset", "signature_request", "vault_document"]
    target_id: uuid.UUID


class LinkOut(BaseModel):
    target_type: str
    target_id: uuid.UUID
    label: str


class DecisionIn(BaseModel):
    decided_on: EntryDate
    title: str = Field(max_length=200)
    summary: str = Field(max_length=2000)
    file_id: uuid.UUID | None = None
    capital_movement_id: uuid.UUID | None = None
    capital_outcome: Literal["lift", "cancel"] | None = None
    # Lever ou annuler une valeur statutaire ou une distribution suspendue (§5.5, §6.B).
    target_type: Literal["statutory_change", "dividend_distribution"] | None = None
    target_id: uuid.UUID | None = None
    target_outcome: Literal["lift", "cancel"] | None = None
    # Nominations, fins de fonction et qualités prévues par la décision (§5.4, #18).
    appointments: list[AppointmentIn] = Field(default_factory=list, max_length=10)
    # Droits des rôles (porteur, 18/11/2026) : toujours confirmés par un fondateur.
    rights: list[RightIn] = Field(default_factory=list, max_length=20)
    # Registre complet (#17) : forme, motifs, participants, liens.
    form: Literal["assembly", "written_consultation", "unanimous_act", "president"] | None = None
    grounds: str | None = Field(default=None, max_length=2000)
    participants: list[ParticipantIn] = Field(default_factory=list, max_length=50)
    links: list[LinkIn] = Field(default_factory=list, max_length=20)

    @field_validator("title", "summary")
    @classmethod
    def _text(cls, value: str) -> str:
        return _clean(value)

    @model_validator(mode="after")
    def _effect(self) -> "DecisionIn":
        if (self.capital_movement_id is None) != (self.capital_outcome is None):
            raise ValueError("un effet sur le capital désigne le mouvement et l'issue")
        target = (self.target_type, self.target_id, self.target_outcome)
        if any(v is not None for v in target) and any(v is None for v in target):
            raise ValueError("un effet désigne le type, l'élément et l'issue")
        if self.capital_movement_id is not None and self.target_type is not None:
            raise ValueError("une décision a un seul effet")
        return self


class DecisionOut(BaseModel):
    id: uuid.UUID
    decided_on: date
    title: str
    summary: str
    file_id: uuid.UUID | None
    capital_movement_id: uuid.UUID | None
    capital_outcome: str | None
    target_type: str | None = None
    target_outcome: str | None = None
    appointments: list[AppointmentOut] = Field(default_factory=list)
    rights: list[RightOut] = Field(default_factory=list)
    form: str | None = None
    grounds: str | None = None
    participants: list[str] = Field(default_factory=list)
    links: list[LinkOut] = Field(default_factory=list)
    recorded_by: str
    recorded_at: datetime
    effective: bool
    can_confirm: bool


class DecisionList(BaseModel):
    decisions: list[DecisionOut]
    # Pour inscrire un changement de droits : les rôles et les droits possibles.
    right_roles: list[str] = Field(default_factory=list)
    right_permissions: list[str] = Field(default_factory=list)


def _confirmed(db: Session, decision_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(DecisionConfirmation.id).where(DecisionConfirmation.decision_id == decision_id)
        )
        is not None
    )


def _people(
    db: Session, ids: Collection[uuid.UUID], at: datetime
) -> dict[uuid.UUID, decision_policy.Person]:
    return {
        uid: decision_policy.Person(uid, frozenset(r.functions), frozenset(r.capacities))
        for uid, r in roles_of_many(db, ids, at).items()
    }


def _organisation(
    db: Session, at: datetime, extra: set[uuid.UUID] | None = None
) -> decision_policy.Organisation:
    """Fonctions en cours et qualités actives des personnes utiles au circuit."""
    role_holders = holders(db, at)
    ids = set(role_holders.presidents | role_holders.finance | role_holders.founders)
    ids |= extra or set()
    return decision_policy.Organisation(tuple(_people(db, sorted(ids), at).values()))


def _appointments(db: Session, decision_id: uuid.UUID) -> list[DecisionAppointment]:
    return list(
        db.scalars(
            select(DecisionAppointment).where(DecisionAppointment.decision_id == decision_id)
        )
    )


def _rights(db: Session, decision_id: uuid.UUID) -> list[DecisionRoleRight]:
    return list(
        db.scalars(select(DecisionRoleRight).where(DecisionRoleRight.decision_id == decision_id))
    )


def _link_label(db: Session, target_type: str, target_id: uuid.UUID) -> str | None:
    """Intitulé de l'élément lié, ou None s'il n'existe pas."""
    from jini.assets.models import Asset
    from jini.objectives.models import Objective
    from jini.signatures.models import SignatureRequest
    from jini.vault.models import VaultDocument

    models: dict[str, Any] = {
        "objective": (Objective, "title"),
        "asset": (Asset, "name"),
        "signature_request": (SignatureRequest, "title"),
        "vault_document": (VaultDocument, "title"),
    }
    model, attribute = models[target_type]
    row = db.get(model, target_id)
    return str(getattr(row, attribute)) if row is not None else None


def _record_of(
    rows: list[DecisionAppointment], changes_rights: bool = False
) -> decision_policy.DecisionRecord:
    return decision_policy.DecisionRecord(
        tuple(
            decision_policy.Effect(
                decision_policy.EffectKind(a.kind),
                a.person_id,
                Function(a.function) if a.function else None,
                Capacity(a.capacity) if a.capacity else None,
            )
            for a in rows
        ),
        changes_rights,
    )


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    return {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(
                PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name
            ).where(PersonProfile.user_id.in_(ids))
        )
    }


@dataclass
class _Parts:
    """Tout ce qui complète une décision, lu en une fois pour la page entière."""

    appointments: list[DecisionAppointment] = field(default_factory=list)
    rights: list[DecisionRoleRight] = field(default_factory=list)
    participants: list[DecisionParticipant] = field(default_factory=list)
    links: list[DecisionLink] = field(default_factory=list)
    effect: DecisionEffect | None = None
    confirmed: bool = False


def _parts(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, _Parts]:
    parts = {i: _Parts() for i in ids}
    for a in db.scalars(
        select(DecisionAppointment).where(DecisionAppointment.decision_id.in_(ids))
    ):
        parts[a.decision_id].appointments.append(a)
    for r in db.scalars(select(DecisionRoleRight).where(DecisionRoleRight.decision_id.in_(ids))):
        parts[r.decision_id].rights.append(r)
    for p in db.scalars(
        select(DecisionParticipant).where(DecisionParticipant.decision_id.in_(ids))
    ):
        parts[p.decision_id].participants.append(p)
    for k in db.scalars(select(DecisionLink).where(DecisionLink.decision_id.in_(ids))):
        parts[k.decision_id].links.append(k)
    for e in db.scalars(select(DecisionEffect).where(DecisionEffect.decision_id.in_(ids))):
        parts[e.decision_id].effect = e
    for c in db.scalars(
        select(DecisionConfirmation.decision_id).where(DecisionConfirmation.decision_id.in_(ids))
    ):
        parts[c].confirmed = True
    return parts


def _outs(db: Session, rows: list[Decision], viewer: uuid.UUID) -> list[DecisionOut]:
    parts_of = _parts(db, [r.id for r in rows])
    organisation = _organisation(db, datetime.now(UTC), {viewer})
    people = {r.recorded_by for r in rows}
    for parts in parts_of.values():
        people |= {a.person_id for a in parts.appointments}
        people |= {p.user_id for p in parts.participants if p.user_id}
    names = _names(db, people)

    def out(row: Decision) -> DecisionOut:
        parts = parts_of[row.id]
        appointed, planned = parts.appointments, parts.rights
        record = _record_of(appointed, bool(planned))
        effective = parts.confirmed or not decision_policy.confirmation_required(
            organisation, row.recorded_by, record
        )
        return DecisionOut(
            target_type=parts.effect.target_type if parts.effect else None,
            target_outcome=parts.effect.outcome if parts.effect else None,
            id=row.id,
            decided_on=row.decided_on,
            title=row.title,
            summary=row.summary,
            file_id=row.file_id,
            capital_movement_id=row.capital_movement_id,
            capital_outcome=row.capital_outcome,
            recorded_by=names.get(row.recorded_by, ""),
            recorded_at=row.recorded_at,
            effective=effective,
            can_confirm=not effective
            and decision_policy.may_confirm(organisation, row.recorded_by, record, viewer).allowed,
            appointments=[
                AppointmentOut(
                    kind=a.kind,
                    person=names.get(a.person_id, ""),
                    function=a.function,
                    capacity=a.capacity,
                )
                for a in appointed
            ],
            rights=[
                RightOut(role=r.role, permission=r.permission, granted=r.granted) for r in planned
            ],
            form=row.form,
            grounds=row.grounds,
            participants=[
                names.get(r.user_id, "") if r.user_id else (r.name or "")
                for r in parts.participants
            ],
            links=[
                LinkOut(
                    target_type=k.target_type,
                    target_id=k.target_id,
                    label=_link_label(db, k.target_type, k.target_id) or "",
                )
                for k in parts.links
            ],
        )

    return [out(row) for row in rows]


def _apply(request: Request, db: Session, row: Decision, actor: uuid.UUID) -> None:
    """La décision prend effet. Une opposition levée rouvre le délai : les fondateurs sont
    prévenus de nouveau, une fois tout enregistré."""
    _take_effect(request, db, row, actor)
    effect = db.scalar(select(DecisionEffect).where(DecisionEffect.decision_id == row.id))
    if row.capital_outcome == "lift" or (effect is not None and effect.outcome == "lift"):
        db.commit()
        notify(
            db,
            request.app.state.mail_sender,
            holders(db, now(request)).founders,
            NotificationTitle.CAPITAL_OBJECTION_OPEN,
        )


def _take_effect(request: Request, db: Session, row: Decision, actor: uuid.UUID) -> None:
    """Levée ou annulation du mouvement suspendu, pouvoirs et droits : chaînés et ancrés."""
    instant = now(request)
    request_anchor(db, "decision.effective", instant)
    _apply_effect(request, db, row, actor)
    _apply_appointments(request, db, row, actor)
    _apply_rights(request, db, row, actor)
    if row.capital_movement_id is None:
        return
    movement = db.get(CapitalMovement, row.capital_movement_id)
    if movement is None:
        raise _refused(422, "movement_not_found", "Mouvement introuvable.")
    period = objection_terms(db, request.app.state.settings)
    policy = as_policy(movement, shareholder_users(db), events_of(db, [movement.id])[movement.id])
    decision = may_resolve(policy, instant, period)
    if not decision.allowed:
        raise _refused(409, "movement_not_suspended", decision.reason or "Refusé.")
    kind = EventKind.LIFTED if row.capital_outcome == "lift" else EventKind.CANCELLED
    record(db, movement, kind, actor=actor, at=instant, reason=f"Décision du {row.decided_on}")


CIRCUITS = {"statutory_change": STATUTES, "dividend_distribution": DIVIDENDS}


def _apply_appointments(request: Request, db: Session, row: Decision, actor: uuid.UUID) -> None:
    """Les fonctions et qualités prévues découlent de la décision, datées de son effet (#18).
    Un compte en attente (#19) devient actif à ce moment."""
    instant = now(request)
    for item in _appointments(db, row.id):
        person = db.get(User, item.person_id)
        if (
            person is not None
            and person.status == "pending"
            and item.kind in ("appoint", "grant_capacity")
        ):
            person.status = "active"
        if item.kind == "appoint" and item.function:
            db.add(
                FunctionAssignment(
                    user_id=item.person_id,
                    function=item.function,
                    department_id=item.department_id,
                    decision_id=row.id,
                    started_at=instant,
                )
            )
        elif item.kind == "grant_capacity" and item.capacity:
            db.add(
                CapacityAssignment(
                    user_id=item.person_id,
                    capacity=item.capacity,
                    decision_id=row.id,
                    started_at=instant,
                )
            )
        elif item.kind == "end_capacity" and item.capacity:
            for held in db.scalars(
                select(CapacityAssignment).where(
                    CapacityAssignment.user_id == item.person_id,
                    CapacityAssignment.capacity == item.capacity,
                    CapacityAssignment.ended_at.is_(None),
                    CapacityAssignment.started_at < instant,
                )
            ):
                held.ended_at = instant
        elif item.kind == "end_function" and item.function:
            query = select(FunctionAssignment).where(
                FunctionAssignment.user_id == item.person_id,
                FunctionAssignment.function == item.function,
                FunctionAssignment.ended_at.is_(None),
                FunctionAssignment.started_at < instant,
            )
            if item.department_id is not None:
                query = query.where(FunctionAssignment.department_id == item.department_id)
            for assignment in db.scalars(query):
                assignment.ended_at = instant
        record_event(
            db,
            category=Category.SECURITY,
            action=f"decision.{item.kind}",
            actor_id=actor,
            resource_type="user",
            resource_id=item.person_id,
            occurred_at=instant,
            after={
                "decision_id": str(row.id),
                "function": item.function,
                "capacity": item.capacity,
            },
            chain=CHAIN,
        )


def _apply_rights(request: Request, db: Session, row: Decision, actor: uuid.UUID) -> None:
    """Les droits prévus s'appliquent aux rôles, datés de l'effet de la décision."""
    instant = now(request)
    for planned in _rights(db, row.id):
        change = RoleRightChange(
            role=planned.role,
            permission=planned.permission,
            granted=planned.granted,
            decision_id=row.id,
            effective_at=instant,
        )
        db.add(change)
        db.flush()
        record_event(
            db,
            category=Category.SECURITY,
            action="role.right_granted" if planned.granted else "role.right_removed",
            actor_id=actor,
            resource_type="role_right",
            resource_id=change.id,
            occurred_at=instant,
            after={"decision_id": row.id, "role": planned.role, "permission": planned.permission},
            chain=CHAIN,
        )


def _apply_effect(request: Request, db: Session, row: Decision, actor: uuid.UUID) -> None:
    """Levée ou annulation d'une valeur statutaire ou d'une distribution suspendue."""
    effect = db.scalar(select(DecisionEffect).where(DecisionEffect.decision_id == row.id))
    if effect is None:
        return
    circuit = CIRCUITS[effect.target_type]
    target = locked(db, circuit, effect.target_id)
    instant = now(request)
    period = objection_terms(db, request.app.state.settings)
    events = circuit_events(db, circuit, [target.id])[target.id]
    decision = may_resolve(circuit_policy(target, events), instant, period)
    if not decision.allowed:
        raise _refused(409, "target_not_suspended", decision.reason or "Refusé.")
    kind = EventKind.LIFTED if effect.outcome == "lift" else EventKind.CANCELLED
    circuit_record(
        db,
        circuit,
        target.id,
        kind,
        actor=actor,
        at=instant,
        reason=f"Décision du {row.decided_on}",
    )


@router.get("/decisions", response_model=DecisionList)
def decisions(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.DECISIONS_READ)],
    db: DB,
) -> DecisionList:
    rows = list(db.scalars(select(Decision).order_by(Decision.decided_on.desc()).limit(500)))
    from jini.policies import role_rights

    return DecisionList(
        decisions=_outs(db, rows, session.user_id),
        right_roles=list(role_rights.ROLES),
        right_permissions=[p.value for p in role_rights.GRANTABLE],
    )


@router.post("/decisions", response_model=DecisionOut, status_code=201)
def record_decision(
    request: Request,
    body: DecisionIn,
    session: Annotated[
        CurrentSession, requires(Permission.DECISIONS_RECORD, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> DecisionOut:
    instant = now(request)
    record = decision_policy.DecisionRecord(
        tuple(
            decision_policy.Effect(
                decision_policy.EffectKind(a.kind), a.person_id, a.function, a.capacity
            )
            for a in body.appointments
        ),
        bool(body.rights),
    )
    for right in body.rights:
        valid = role_rights.may_change(
            role_rights.RightChange(right.role, right.permission, right.granted)
        )
        if not valid.allowed:
            raise _refused(422, "decision_rights_invalid", valid.reason or "Droit refusé.")
    # ADR-0017, §5.4 : le Président ou la finance inscrivent ; la présidence, un fondateur.
    allowed = decision_policy.may_record(
        _people(db, [session.user_id], instant)[session.user_id], record
    )
    if not allowed.allowed:
        raise _refused(403, "decision_record_refused", allowed.reason or "Refusé.")
    for item in body.appointments:
        person = db.get(User, item.person_id)
        # Un compte en attente (lien d'inscription, #19) reçoit sa première qualité ou fonction
        # par une décision ; un compte désactivé, jamais.
        pending_ok = (
            person is not None
            and person.status == "pending"
            and item.kind in ("appoint", "grant_capacity")
        )
        if person is None or (person.status != "active" and not pending_ok):
            raise _refused(422, "person_not_found", "Personne introuvable ou inactive.")
        head = item.function is Function.DEPARTMENT_HEAD and item.kind == "appoint"
        if head and (item.department_id is None or db.get(Department, item.department_id) is None):
            raise _refused(422, "department_required", "Un responsable a un pôle.")
    for participant in body.participants:
        if (participant.user_id is None) == (not (participant.name or "").strip()):
            raise _refused(422, "participant_invalid", "Un participant : un compte ou un nom.")
        if participant.user_id is not None and db.get(User, participant.user_id) is None:
            raise _refused(422, "participant_invalid", "Participant introuvable.")
    for link in body.links:
        if _link_label(db, link.target_type, link.target_id) is None:
            raise _refused(422, "link_not_found", "Élément lié introuvable.")
    if body.decided_on > local_day(instant):
        raise _refused(422, "decision_in_future", "Une décision ne peut pas être datée du futur.")
    if body.file_id is not None:
        owner = db.scalar(select(StoredFile.uploaded_by).where(StoredFile.id == body.file_id))
        if owner != session.user_id:
            raise _refused(422, "file_not_found", "Document introuvable.")
    if (
        body.capital_movement_id is not None
        and db.get(CapitalMovement, body.capital_movement_id) is None
    ):
        raise _refused(422, "movement_not_found", "Mouvement introuvable.")
    if body.target_type is not None and body.target_id is not None:
        model = CIRCUITS[body.target_type].model
        if db.get(model, body.target_id) is None:
            raise _refused(422, "target_not_found", "Élément visé introuvable.")
    row = Decision(
        decided_on=body.decided_on,
        title=body.title,
        summary=body.summary,
        file_id=body.file_id,
        capital_movement_id=body.capital_movement_id,
        capital_outcome=body.capital_outcome,
        recorded_by=session.user_id,
        recorded_at=instant,
        form=body.form,
        grounds=_clean(body.grounds) if body.grounds and body.grounds.strip() else None,
    )
    db.add(row)
    db.flush()
    for participant in body.participants:
        db.add(
            DecisionParticipant(
                decision_id=row.id,
                user_id=participant.user_id,
                name=(participant.name or "").strip() or None
                if participant.user_id is None
                else None,
            )
        )
    for link in body.links:
        db.add(
            DecisionLink(decision_id=row.id, target_type=link.target_type, target_id=link.target_id)
        )
    for item in body.appointments:
        db.add(
            DecisionAppointment(
                decision_id=row.id,
                kind=item.kind,
                person_id=item.person_id,
                function=item.function.value if item.function else None,
                capacity=item.capacity.value if item.capacity else None,
                department_id=item.department_id,
            )
        )
    for right in body.rights:
        db.add(
            DecisionRoleRight(
                decision_id=row.id,
                role=right.role,
                permission=right.permission,
                granted=right.granted,
            )
        )
    if body.target_type is not None and body.target_id and body.target_outcome:
        db.add(
            DecisionEffect(
                decision_id=row.id,
                target_type=body.target_type,
                target_id=body.target_id,
                outcome=body.target_outcome,
            )
        )
        db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="decision.recorded",
        actor_id=session.user_id,
        resource_type="decision",
        resource_id=row.id,
        occurred_at=instant,
        after={"capital_movement_id": row.capital_movement_id, "outcome": row.capital_outcome},
        rationale=row.title,
        context=_context(request),
        chain=CHAIN,
    )
    db.flush()
    # Inscription ancrée tout de suite (#18), comme la confirmation et l'effet.
    request_anchor(db, "decision.recorded", instant)
    organisation = _organisation(db, instant, {session.user_id})
    if not decision_policy.confirmation_required(organisation, session.user_id, record):
        _apply(request, db, row, session.user_id)
    else:
        confirmers = decision_policy.eligible_confirmers(organisation, session.user_id, record)
        if confirmers.allowed:
            notify(
                db,
                request.app.state.mail_sender,
                confirmers.eligible,
                NotificationTitle.DECISION_TO_CONFIRM,
                path=DECISIONS_PATH,
            )
        else:
            # §5.1 : personne d'éligible pour confirmer → la décision reste bloquée, et les
            # fondateurs sont alertés ; jamais de confirmation automatique.
            logger.warning("Décision inscrite sans personne éligible pour la confirmer")
            _alert_blocked(request, db, instant)
    if decision_policy.alerts_founders(session.user_id, record):
        _alert_founders(request, db, instant, NotificationTitle.DECISION_SENSITIVE)
    return _outs(db, [row], session.user_id)[0]


def _alert_blocked(request: Request, db: Session, at: datetime) -> None:
    _alert_founders(request, db, at, NotificationTitle.DECISION_BLOCKED)


def _alert_founders(request: Request, db: Session, at: datetime, title: NotificationTitle) -> None:
    recipients = founder_emails(db, at)
    if not recipients:
        logger.error("Aucun fondateur à alerter")
        return
    try:
        request.app.state.mail_sender.send(
            tuple(recipients),
            NotificationAction(title, DECISIONS_PATH),
        )
    except MailSendError:
        logger.exception("Alerte aux fondateurs non envoyée")


@router.post("/decisions/{decision_id}/confirm", response_model=DecisionOut)
def confirm(
    request: Request,
    decision_id: uuid.UUID,
    session: Annotated[
        CurrentSession, requires(Permission.DECISIONS_RECORD, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> DecisionOut:
    one_at_a_time(db, "decision", decision_id)
    row = db.get(Decision, decision_id)
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    instant = now(request)
    record = _record_of(_appointments(db, row.id), bool(_rights(db, row.id)))
    organisation = _organisation(db, instant, {session.user_id, row.recorded_by})
    if _confirmed(db, row.id) or not decision_policy.confirmation_required(
        organisation, row.recorded_by, record
    ):
        raise _refused(409, "decision_already_effective", "Décision déjà effective.")
    allowed = decision_policy.may_confirm(organisation, row.recorded_by, record, session.user_id)
    if not allowed.allowed:
        raise _refused(
            403, "decision_confirm_refused", "Confirmation par une autre personne habilitée."
        )
    db.add(
        DecisionConfirmation(
            decision_id=row.id, confirmed_by=session.user_id, confirmed_at=now(request)
        )
    )
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="decision.confirmed",
        actor_id=session.user_id,
        resource_type="decision",
        resource_id=row.id,
        occurred_at=now(request),
        context=_context(request),
        chain=CHAIN,
    )
    _apply(request, db, row, session.user_id)
    return _outs(db, [row], session.user_id)[0]
