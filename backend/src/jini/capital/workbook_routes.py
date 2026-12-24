"""Import du classeur réel « COMPTA » : aperçu avec paramètres, puis enregistrement (17/11).

- `POST /api/capital/import/workbook/preview` : lecture feuille par feuille, puis le plan calculé
  avec les paramètres saisis (valeur d'une action, prix par phase, nature des charges fixes,
  sort des excédents, date des apports). Rien n'est écrit ; on peut changer un prix et revoir.
- `POST /api/capital/import/workbook` : le serveur RELIT le fichier et refait tous les calculs
  (le client n'envoie que des paramètres, jamais de résultats). Tout ou rien : la moindre ligne
  bloquée, un total du fichier faux ou un classeur déjà importé refusent l'ensemble.
  Les souscriptions et libérations deviennent des propositions du circuit 5.2 ; le reste
  (excédents non souscrits, charges fixes, promesses, prêts) est gardé avec l'import.
"""

import hashlib
import json
import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.capital.import_models import CapitalImport, CapitalImportLine
from jini.capital.import_routes import _shareholder_keys
from jini.capital.models import CapitalMovement
from jini.capital.routes import MovementIn, alert_blocked, create_movement
from jini.capital.service import CHAIN
from jini.capital.workbook import normalize
from jini.capital.workbook_plan import (
    ChargesNature,
    Excess,
    ExcessChoice,
    PlannedLine,
    Settings,
    phase_columns,
    plan_workbook,
)
from jini.capital.workbook_preview import Kind, PreviewTable, preview_workbook
from jini.dates import EntryDate
from jini.db.session import db_session
from jini.files.routes import read_own_file
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now

router = APIRouter(tags=["capital"])
DB = Annotated[Session, Depends(db_session, scope="function")]

Amount = Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=2)]


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _why(value: str | None) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())
    if len(value) < 3:
        raise ValueError("pourquoi trop court")
    return value


class ExcessIn(BaseModel):
    sheet: str = Field(max_length=80)
    line: int = Field(ge=1, le=100_000)
    choice: ExcessChoice
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str | None:
        return _why(value)


class SettingsIn(BaseModel):
    share_value: Amount | None = None
    phase_prices: dict[str, Amount] = Field(default_factory=dict, max_length=20)
    charges_nature: ChargesNature | None = None
    charges_rationale: str | None = Field(default=None, max_length=500)
    occurred_on: EntryDate | None = None
    excess: list[ExcessIn] = Field(default_factory=list, max_length=500)

    @field_validator("charges_rationale")
    @classmethod
    def _charges_why(cls, value: str | None) -> str | None:
        return _why(value)

    @model_validator(mode="after")
    def _complete(self) -> "SettingsIn":
        if self.charges_nature is not None and self.charges_rationale is None:
            raise ValueError("la nature des charges fixes demande un pourquoi")
        if any(len(k) > 120 for k in self.phase_prices):
            raise ValueError("libellé de phase trop long")
        return self

    def as_settings(self) -> Settings:
        return Settings(
            share_value=self.share_value,
            phase_prices=dict(self.phase_prices),
            charges_nature=self.charges_nature,
            charges_rationale=self.charges_rationale,
            excess={(e.sheet, e.line): Excess(e.choice, e.rationale) for e in self.excess},
            occurred_on=self.occurred_on,
        )


class PreviewIn(BaseModel):
    file_id: uuid.UUID
    settings: SettingsIn = Field(default_factory=SettingsIn)


class WorkbookLineOut(BaseModel):
    line: int
    label: str
    known: bool
    # Montants en texte décimal exact (jamais de flottant).
    amounts: dict[str, str | None]
    texts: dict[str, str]
    problems: list[str]


class WorkbookTableOut(BaseModel):
    sheet: str
    header_row: int
    kind: str
    status: str
    columns: list[str]
    lines: list[WorkbookLineOut]
    problems: list[str]


class SubscribeOut(BaseModel):
    shares: int
    unit_price: Decimal
    subscribed: Decimal
    paid: Decimal


class PlanLineOut(BaseModel):
    sheet: str
    line: int
    kind: str
    amount: Decimal
    excess: Decimal
    excess_choice: str | None
    subscribe: list[SubscribeOut]
    promised: dict[str, int]
    ready: bool
    blocking: list[str]


class WorkbookPreviewOut(BaseModel):
    tables: list[WorkbookTableOut]
    problems: list[str]
    phases: list[str]
    plan: list[PlanLineOut]
    # Un classeur au contenu identique a déjà été importé : un second import est refusé.
    already_imported: bool


def _read(
    request: Request, db: Session, session: CurrentSession, file_id: uuid.UUID
) -> tuple[list[PreviewTable], list[str], dict[str, uuid.UUID], str]:
    row, data = read_own_file(request, db, session.user_id, file_id)
    if row.kind != "xlsx":
        raise _refused(415, "import_type_refused", "Un fichier Excel (XLSX) est attendu.")
    keys = _shareholder_keys(db)
    try:
        tables, problems = preview_workbook(data, set(keys))
    except Exception as exc:  # XLSX valide mais illisible
        raise _refused(422, "import_unreadable", "Fichier Excel illisible.") from exc
    return tables, problems, keys, fingerprint(tables)


def fingerprint(tables: list[PreviewTable]) -> str:
    """Empreinte du contenu lu (feuilles, lignes, montants), pas des octets du fichier : un
    classeur simplement réenregistré garde la même empreinte et ne s'importe pas deux fois."""
    content = [
        [
            t.sheet,
            t.columns,
            [
                [line.line, line.label, {k: str(v) for k, v in line.amounts.items()}, line.texts]
                for line in t.lines
            ],
        ]
        for t in tables
        if t.kind is not Kind.OTHER
    ]
    canonical = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _table_out(t: PreviewTable) -> WorkbookTableOut:
    return WorkbookTableOut(
        sheet=t.sheet,
        header_row=t.header_row,
        kind=t.kind.value,
        status=t.status.value,
        columns=t.columns,
        lines=[
            WorkbookLineOut(
                line=line.line,
                label=line.label,
                known=line.known,
                amounts={k: None if v is None else str(v) for k, v in line.amounts.items()},
                texts=line.texts,
                problems=line.problems,
            )
            for line in t.lines
        ],
        problems=t.problems,
    )


def _plan_out(p: PlannedLine) -> PlanLineOut:
    return PlanLineOut(
        sheet=p.sheet,
        line=p.line,
        kind=p.kind.value,
        amount=p.amount,
        excess=p.excess,
        excess_choice=p.excess_choice.value if p.excess_choice else None,
        subscribe=[
            SubscribeOut(
                shares=s.shares, unit_price=s.unit_price, subscribed=s.subscribed, paid=s.paid
            )
            for s in p.subscribe
        ],
        promised=p.promised,
        ready=p.ready,
        blocking=p.blocking,
    )


def _already(db: Session, digest: str) -> bool:
    return (
        db.scalar(select(CapitalImport.id).where(CapitalImport.content_sha256 == digest))
        is not None
    )


@router.post("/capital/import/workbook/preview", response_model=WorkbookPreviewOut)
def preview(
    request: Request,
    body: PreviewIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_PROPOSE, csrf=True)],
    db: DB,
) -> WorkbookPreviewOut:
    """Lecture et plan calculé avec les paramètres saisis ; rien n'est écrit."""
    tables, problems, _, digest = _read(request, db, session, body.file_id)
    plan = plan_workbook(tables, body.settings.as_settings())
    return WorkbookPreviewOut(
        tables=[_table_out(t) for t in tables],
        problems=problems,
        phases=phase_columns(tables),
        plan=[_plan_out(p) for p in plan],
        already_imported=_already(db, digest),
    )


class CommitIn(BaseModel):
    file_id: uuid.UUID
    settings: SettingsIn
    rationale: str = Field(max_length=500)

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str | None:
        return _why(value)


class CommitOut(BaseModel):
    import_id: uuid.UUID
    movements: int
    blocked: int
    kept: int


def _movement(
    request: Request,
    db: Session,
    session: CurrentSession,
    values: dict[str, Any],
) -> tuple[CapitalMovement, bool]:
    return create_movement(
        request, db, session, MovementIn.model_validate(values), check_holdings=False
    )


@router.post("/capital/import/workbook", response_model=CommitOut, status_code=201)
def commit(
    request: Request,
    body: CommitIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_PROPOSE, csrf=True)],
    db: DB,
) -> CommitOut:
    instant = now(request)
    tables, problems, keys, digest = _read(request, db, session, body.file_id)
    if _already(db, digest):
        raise _refused(409, "import_already_done", "Ce classeur a déjà été importé.")
    file_problems = problems + [p for t in tables if t.kind is not Kind.OTHER for p in t.problems]
    if file_problems:
        raise _refused(422, "import_file_problem", file_problems[0])
    settings = body.settings.as_settings()
    plan = plan_workbook(tables, settings)
    if not plan:
        raise _refused(422, "import_empty", "Aucun tableau reconnu dans ce classeur.")
    for line in plan:
        if not line.ready:
            raise _refused(
                422, "import_line_problem", f"{line.sheet}, ligne {line.line} : {line.blocking[0]}"
            )
    record = CapitalImport(
        file_id=body.file_id,
        content_sha256=digest,
        share_value=settings.share_value,
        phase_prices={k: str(v) for k, v in settings.phase_prices.items()},
        charges_nature=settings.charges_nature.value if settings.charges_nature else None,
        charges_rationale=settings.charges_rationale,
        occurred_on=settings.occurred_on,
        rationale=body.rationale,
        actor_id=session.user_id,
        recorded_at=instant,
    )
    db.add(record)
    try:
        db.flush()
    except IntegrityError as exc:  # import concurrent du même classeur
        db.rollback()
        raise _refused(409, "import_already_done", "Ce classeur a déjà été importé.") from exc
    created = blocked = 0
    for line in plan:
        shareholder_id = keys.get(normalize(line.label)) if line.known else None
        movement_ids: list[str] = []
        for part in line.subscribe:
            if shareholder_id is None or settings.occurred_on is None:  # exclu par le plan
                raise _refused(422, "import_line_problem", "Ligne incomplète.")
            why = f"Import du classeur, {line.sheet} ligne {line.line} : {body.rationale}"[:500]
            subscription, is_blocked = _movement(
                request,
                db,
                session,
                {
                    "type": "subscription",
                    "shareholder_id": str(shareholder_id),
                    "shares": part.shares,
                    "unit_price": str(part.unit_price),
                    "currency": "XAF",
                    "amount_original": str(part.subscribed),
                    "occurred_on": settings.occurred_on.isoformat(),
                    "rationale": why,
                },
            )
            movement_ids.append(str(subscription.id))
            created += 1
            blocked += int(is_blocked)
            if part.paid > 0:
                payment, is_blocked = _movement(
                    request,
                    db,
                    session,
                    {
                        "type": "capital_payment",
                        "shareholder_id": str(shareholder_id),
                        "subscription_id": str(subscription.id),
                        "shares": 0,
                        "currency": "XAF",
                        "amount_original": str(part.paid),
                        "occurred_on": settings.occurred_on.isoformat(),
                        "rationale": why,
                    },
                )
                movement_ids.append(str(payment.id))
                created += 1
                blocked += int(is_blocked)
        excess = settings.excess.get((line.sheet, line.line))
        choice: str | None = None
        choice_why: str | None = None
        if line.kind is Kind.CAPITAL_CONTRIBUTIONS and excess is not None and line.excess > 0:
            choice, choice_why = excess.choice.value, excess.rationale
        elif line.kind is Kind.FIXED_CHARGES and settings.charges_nature is not None:
            choice, choice_why = settings.charges_nature.value, settings.charges_rationale
        db.add(
            CapitalImportLine(
                import_id=record.id,
                sheet=line.sheet,
                row=line.line,
                kind=line.kind.value,
                shareholder_id=shareholder_id,
                label=None if shareholder_id else line.label,
                amount=line.amount,
                excess=line.excess or None,
                choice=choice,
                choice_rationale=choice_why,
                promised=line.promised or None,
                movement_ids=movement_ids or None,
            )
        )
    db.flush()
    # Journal : uniquement des identifiants et des comptes.
    record_event(
        db,
        category=Category.BUSINESS,
        action="capital_workbook_import.recorded",
        actor_id=session.user_id,
        resource_type="capital_import",
        resource_id=record.id,
        occurred_at=instant,
        after={"file_id": body.file_id, "movements": created, "lines": len(plan)},
        rationale=body.rationale,
        chain=CHAIN,
    )
    db.commit()
    if blocked:
        alert_blocked(request, db, instant)
    return CommitOut(import_id=record.id, movements=created, blocked=blocked, kept=len(plan))
