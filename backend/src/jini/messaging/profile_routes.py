"""Carte de profil et fichiers d'une conversation (SPEC §6.L, ADR-0054, #210).

Menaces : la carte dit plus que l'annuaire (réponse filtrée : ni mail, ni téléphone, ni contrat) ;
« En commun » révèle un groupe ou un canal privé que je ne lis pas (parti de mes conversations, puis
gardé si l'autre la lit aussi) ; l'onglet Documents montre un fichier dont le message m'est caché
(mêmes bornes que les messages ; un message supprimé retire son fichier tout de suite).
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from jini.files.types import FileKind
from jini.identity.models import FunctionAssignment
from jini.identity.roles import Function
from jini.identity.sessions import now
from jini.messaging import service
from jini.messaging.access import DB, Reader, cipher, conversation, refused, reveal
from jini.messaging.models import Attachment, Message
from jini.messaging.routes import IMAGES
from jini.organisation.models import Department, PersonProfile
from jini.policies import messaging as policy

router = APIRouter(prefix="/messaging", tags=["messaging"])
FILES_SHOWN = 100
Before = Annotated[int | None, Field(ge=0, le=2**63 - 1)]


class CardFunction(BaseModel):
    function: str
    department: str | None


class PersonCard(BaseModel):
    """Rien de plus que l'annuaire ; nom, photo, statut et présence viennent de la liste."""

    id: uuid.UUID
    functions: list[CardFunction]
    # Responsable, d'après l'organigramme.
    manager: uuid.UUID | None
    can_write: bool
    # Conversations que les deux personnes lisent, sans les conversations à deux.
    common: list[uuid.UUID]
    teams: list[uuid.UUID]


class FileLine(BaseModel):
    id: uuid.UUID
    seq: int
    name: str
    kind: str
    size_bytes: int
    image: bool
    author_id: uuid.UUID
    at: datetime
    message_id: uuid.UUID
    thread_id: uuid.UUID | None


class FileList(BaseModel):
    files: list[FileLine]
    has_older: bool


@router.get("/people/{person_id}/card", response_model=PersonCard)
def card(request: Request, person_id: uuid.UUID, session: Reader, db: DB) -> PersonCard:
    at = now(request)
    me = service.person(db, session.user_id, at)
    other = service.person(db, person_id, at)
    if not other.member or db.get(PersonProfile, person_id) is None:
        raise refused(404, "person_not_found", "Personne introuvable.")
    current = (
        FunctionAssignment.started_at <= at,
        or_(FunctionAssignment.ended_at.is_(None), FunctionAssignment.ended_at > at),
    )
    # Seulement les fonctions en vigueur : une initialisation à confirmer n'en donne pas.
    held = [
        (function, department)
        for function, department in db.execute(
            select(FunctionAssignment.function, FunctionAssignment.department_id)
            .where(FunctionAssignment.user_id == person_id, *current)
            .order_by(FunctionAssignment.started_at)
        )
        if function in other.roles
    ]
    departments = {
        d.id: d.name
        for d in db.scalars(select(Department).where(Department.id.in_([d for _, d in held if d])))
    }
    heads = db.scalars(
        select(FunctionAssignment.user_id)
        .where(
            FunctionAssignment.department_id.in_(other.departments - other.heads),
            FunctionAssignment.function == Function.DEPARTMENT_HEAD.value,
            FunctionAssignment.user_id != person_id,
            *current,
        )
        .order_by(FunctionAssignment.started_at)
    ).all()
    able = service.people(db, set(heads), at)
    mine = service.visible_conversations(db, me) if me.id != person_id else []
    known = service.teams_of(db, me)
    return PersonCard(
        id=person_id,
        functions=[
            CardFunction(function=f, department=departments.get(d) if d else None) for f, d in held
        ],
        manager=next((uid for uid in heads if able[uid].member), None),
        can_write=policy.may_contact(me, other),
        common=[
            s.row.id
            for s in mine
            if s.row.kind in ("group", "private") and policy.may_read(other, s.rule)
        ],
        teams=[
            tid
            for tid, (team, _) in known.items()
            if me.id != person_id and policy.in_team(me, team) and policy.in_team(other, team)
        ],
    )


@router.get("/conversations/{conversation_id}/files", response_model=FileList)
def files(
    request: Request, conversation_id: uuid.UUID, session: Reader, db: DB, before: Before = None
) -> FileList:
    """« Envoyés ici » : chaque fichier, visible exactement comme son message."""
    me = service.person(db, session.user_id, now(request))
    box = cipher(request)
    seen = conversation(db, me, conversation_id)
    query = (
        select(Attachment, Message)
        .join(Message, Message.id == Attachment.message_id)
        .where(
            Message.conversation_id == seen.row.id,
            Message.seq > seen.hidden_until,
            Message.deleted_at.is_(None),
            Attachment.erased_at.is_(None),
        )
        .order_by(Message.seq.desc(), Attachment.uploaded_at, Attachment.id)
    )
    if before is not None:
        query = query.where(Message.seq < before)
    rows = db.execute(query.limit(FILES_SHOWN + 1)).all()
    kept = rows[:FILES_SHOWN]
    if len(rows) > FILES_SHOWN and rows[FILES_SHOWN][1].id == kept[-1][1].id:
        # Un message garde tous ses fichiers sur la même page (dix au plus).
        kept = [pair for pair in kept if pair[1].id != kept[-1][1].id]
    return FileList(
        files=[
            FileLine(
                id=f.id,
                seq=m.seq,
                name=reveal(box, f.name, f.id) or "Fichier",
                kind=f.kind,
                size_bytes=f.size_bytes,
                image=FileKind(f.kind) in IMAGES,
                author_id=m.author_id,
                at=m.created_at,
                message_id=m.id,
                thread_id=m.thread_id,
            )
            for f, m in kept
        ],
        has_older=len(rows) > len(kept),
    )
