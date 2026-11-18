"""Documents remplis par Jini : routes (SPEC §6.H, D45, RG-28).

- `GET /api/documents/templates` : les modèles, leur version en vigueur et s'ils sont validés ;
- `POST /api/documents/templates` : le Président publie une version (pourquoi obligatoire ; une
  décision du registre citée la rend « validée ») ;
- `POST /api/documents/generate` : remplit un modèle à partir d'une cession d'actions ou d'une
  décision et crée le PDF dans les fichiers de la personne, prêt à être envoyé à la signature.
Les montants, le capital et les totaux sont calculés par Jini ; un modèle non validé porte
« PROVISOIRE, à valider » sur chaque page.
"""

import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.capital.models import CapitalMovement, CapitalMovementEvent, Shareholder
from jini.company_settings.service import current
from jini.config import Settings
from jini.db.session import db_session
from jini.decisions.models import Decision, DecisionParticipant
from jini.documents.models import DocumentTemplateVersion
from jini.files.models import StoredFile
from jini.files.routes import _store
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.organisation.models import PersonProfile
from jini.policies import templates as policy
from jini.signatures import certificate

router = APIRouter(tags=["documents"])
DB = Annotated[Session, Depends(db_session)]
WATERMARK = "PROVISOIRE, à valider"
LIBREVILLE = timezone(timedelta(hours=1), "WAT")
FORMS = {
    "assembly": "assemblée",
    "written_consultation": "consultation écrite",
    "unanimous_act": "acte signé par tous les associés",
    "president": "décision du Président",
}
TemplateKey = Literal["share_transfer_act", "share_transfer_order", "decision_minutes"]


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


class TemplateOut(BaseModel):
    key: str
    title: str
    source: str
    variables: list[str]
    body: str
    validated: bool
    version: int  # 0 : modèle de départ


class TemplateList(BaseModel):
    templates: list[TemplateOut]


class TemplateIn(BaseModel):
    key: TemplateKey
    body: str = Field(max_length=policy.MAX_BODY)
    rationale: str = Field(min_length=3, max_length=500)
    decision_id: uuid.UUID | None = None


class GenerateIn(BaseModel):
    key: TemplateKey
    source_id: uuid.UUID


class Generated(BaseModel):
    file_id: uuid.UUID
    name: str
    provisional: bool


def _current(db: Session, key: str) -> tuple[str, bool, int]:
    row = db.scalar(
        select(DocumentTemplateVersion)
        .where(DocumentTemplateVersion.template_key == key)
        .order_by(DocumentTemplateVersion.seq.desc())
        .limit(1)
    )
    if row is None:
        return policy.DEFAULTS[key].body, False, 0
    count = db.scalar(
        select(func.count(DocumentTemplateVersion.id)).where(
            DocumentTemplateVersion.template_key == key
        )
    )
    return row.body, row.decision_id is not None, int(count or 0)


@router.get("/documents/templates", response_model=TemplateList)
def templates(
    session: Annotated[CurrentSession, requires(Permission.SIGNATURES_SEND)], db: DB
) -> TemplateList:
    result = []
    for key, template in policy.DEFAULTS.items():
        body, validated, version = _current(db, key)
        result.append(
            TemplateOut(
                key=key,
                title=template.title,
                source=template.source,
                variables=list(template.variables),
                body=body,
                validated=validated,
                version=version,
            )
        )
    return TemplateList(templates=result)


@router.post("/documents/templates", response_model=TemplateOut)
def publish(
    request: Request,
    body: TemplateIn,
    session: Annotated[
        CurrentSession, requires(Permission.SETTINGS_MANAGE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> TemplateOut:
    template = policy.DEFAULTS[body.key]
    problem = policy.valid_body(template, body.body)
    if problem:
        raise _refused(422, "template_invalid", problem)
    if body.decision_id is not None and db.get(Decision, body.decision_id) is None:
        raise _refused(422, "decision_not_found", "Décision introuvable.")
    at = now(request)
    row = DocumentTemplateVersion(
        template_key=body.key,
        body=body.body,
        decision_id=body.decision_id,
        rationale=body.rationale.strip(),
        created_by=session.user_id,
        created_at=at,
    )
    db.add(row)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="document_template.published",
        actor_id=session.user_id,
        resource_type="document_template",
        resource_id=row.id,
        occurred_at=at,
        after={"key": body.key, "validated": body.decision_id is not None},
        rationale=row.rationale,
    )
    current_body, validated, version = _current(db, body.key)
    return TemplateOut(
        key=body.key,
        title=template.title,
        source=template.source,
        variables=list(template.variables),
        body=current_body,
        validated=validated,
        version=version,
    )


def _name(db: Session, user_id: uuid.UUID | None) -> str:
    if user_id is None:
        return ""
    row = db.execute(
        select(PersonProfile.given_name, PersonProfile.family_name).where(
            PersonProfile.user_id == user_id
        )
    ).first()
    return f"{row[0]} {row[1]}" if row else ""


def _company(settings: Settings, db: Session) -> dict[str, str]:
    # Capital social calculé : souscriptions effectives du registre (RG-06).
    effective = select(CapitalMovementEvent.movement_id).where(
        CapitalMovementEvent.kind == "effective"
    )
    capital = db.scalar(
        select(func.coalesce(func.sum(CapitalMovement.amount_xaf), 0)).where(
            CapitalMovement.type == "subscription", CapitalMovement.id.in_(effective)
        )
    )
    return {
        "company_name": settings.company_name,
        "company_address": settings.company_address or "",
        "company_rccm": settings.company_rccm or "",
        "company_capital_xaf": policy.xaf(int(capital or 0)),
        "today": datetime.now(UTC).astimezone(LIBREVILLE).strftime("%d/%m/%Y"),
    }


def _fr(day: date) -> str:
    return day.strftime("%d/%m/%Y")


def _transfer_context(db: Session, movement_id: uuid.UUID) -> dict[str, str]:
    movement = db.get(CapitalMovement, movement_id)
    if movement is None or movement.type != "share_transfer":
        raise _refused(404, "source_not_found", "Cession introuvable.")
    buyer = db.get(Shareholder, movement.shareholder_id)
    seller = (
        db.get(Shareholder, movement.from_shareholder_id) if movement.from_shareholder_id else None
    )
    unit = int(movement.unit_price or 0)
    return {
        "seller": _name(db, seller.user_id if seller else None),
        "buyer": _name(db, buyer.user_id if buyer else None),
        "shares": policy.xaf(movement.shares),
        "unit_price_xaf": policy.xaf(unit) if unit else "",
        # Calcul automatique : prix total = actions fois prix unitaire (sinon le montant saisi).
        "total_xaf": policy.xaf(movement.shares * unit if unit else int(movement.amount_xaf)),
        "transfer_date": _fr(movement.occurred_on),
    }


def _decision_context(db: Session, decision_id: uuid.UUID) -> dict[str, str]:
    decision = db.get(Decision, decision_id)
    if decision is None:
        raise _refused(404, "source_not_found", "Décision introuvable.")
    participants = [
        _name(db, p.user_id) if p.user_id else (p.name or "")
        for p in db.scalars(
            select(DecisionParticipant).where(DecisionParticipant.decision_id == decision.id)
        )
    ]
    return {
        "decision_title": decision.title,
        "decision_date": _fr(decision.decided_on),
        "decision_form": FORMS.get(decision.form or "", ""),
        "decision_summary": decision.summary,
        "decision_grounds": decision.grounds or "",
        "participants": ", ".join(p for p in participants if p),
    }


@router.post("/documents/generate", response_model=Generated, status_code=201)
def generate(
    request: Request,
    body: GenerateIn,
    session: Annotated[CurrentSession, requires(Permission.SIGNATURES_SEND, csrf=True)],
    db: DB,
) -> Generated:
    template = policy.DEFAULTS[body.key]
    settings = current(request, db)
    context = _company(settings, db)
    if template.source == "share_transfer":
        context |= _transfer_context(db, body.source_id)
    else:
        context |= _decision_context(db, body.source_id)
    text_body, validated, _ = _current(db, body.key)
    lines = policy.fill(text_body, context).splitlines()
    pdf = certificate.render(lines, watermark=None if validated else WATERMARK)
    at = now(request)
    name = f"{template.title} - {context.get('buyer') or context.get('decision_title', '')}"[:150]
    key = f"documents/{at:%Y/%m}/{uuid.uuid4()}"
    _store(request).put(key, pdf, "application/pdf")
    row = StoredFile(
        storage_key=key,
        original_name=f"{name}.pdf",
        kind="pdf",
        size_bytes=len(pdf),
        sha256=hashlib.sha256(pdf).digest(),
        uploaded_by=session.user_id,
        uploaded_at=at,
    )
    db.add(row)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="document.generated",
        actor_id=session.user_id,
        resource_type="file",
        resource_id=row.id,
        occurred_at=at,
        after={"key": body.key, "source_id": body.source_id, "validated": validated},
    )
    return Generated(file_id=row.id, name=row.original_name, provisional=not validated)
