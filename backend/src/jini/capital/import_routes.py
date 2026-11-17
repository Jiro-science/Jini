"""Import de l'Excel du registre : prévisualisation, puis proposition des lignes retenues (#88).

- `POST /api/capital/import/preview` : le fichier (déjà téléversé par la personne, #21, type XLSX
  vérifié) est lu ligne par ligne ; chaque ligne arrive avec ses problèmes. Rien n'est écrit.
- `POST /api/capital/import` : le serveur RELIT le fichier et propose les lignes retenues, sans
  problème, avec les mêmes contrôles qu'une saisie (circuit 5.2) : le client n'envoie que des
  numéros de ligne, jamais de valeurs. Tout ou rien.
Les mouvements importés sont des propositions : validation par le Président, délai d'opposition,
puis vérification par chaque associé (D20).
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.capital.importer import ImportRow, normalize, parse
from jini.capital.models import CapitalMovement, Shareholder
from jini.capital.routes import MovementIn, alert_blocked, create_movement
from jini.capital.service import CHAIN
from jini.capital.workbook_preview import preview_workbook
from jini.db.session import db_session
from jini.files.routes import read_own_file
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.organisation.models import PersonProfile

router = APIRouter(tags=["capital"])
DB = Annotated[Session, Depends(db_session)]


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _shareholder_keys(db: Session) -> dict[str, uuid.UUID]:
    """« prénom nom », « nom prénom » et adresse, normalisés → actionnaire."""
    keys: dict[str, uuid.UUID] = {}
    rows = db.execute(
        select(
            Shareholder.id, PersonProfile.given_name, PersonProfile.family_name, PersonProfile.email
        ).join(PersonProfile, PersonProfile.user_id == Shareholder.user_id)
    ).all()
    for shareholder_id, given, family, email in rows:
        for key in (f"{given} {family}", f"{family} {given}", email or ""):
            if key.strip():
                keys[normalize(key)] = shareholder_id
    return keys


def _read(
    request: Request, db: Session, session: CurrentSession, file_id: uuid.UUID
) -> tuple[list[ImportRow], list[str]]:
    row, data = read_own_file(request, db, session.user_id, file_id)
    if row.kind != "xlsx":
        raise _refused(415, "import_type_refused", "Un fichier Excel (XLSX) est attendu.")
    try:
        return parse(data, _shareholder_keys(db))
    except Exception as exc:  # fichier XLSX valide mais illisible comme registre
        raise _refused(422, "import_unreadable", "Fichier Excel illisible.") from exc


class PreviewIn(BaseModel):
    file_id: uuid.UUID


class PreviewRow(BaseModel):
    line: int
    values: dict[str, Any]
    problems: list[str]


class PreviewOut(BaseModel):
    rows: list[PreviewRow]
    problems: list[str]


@router.post("/capital/import/preview", response_model=PreviewOut)
def preview(
    request: Request,
    body: PreviewIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_PROPOSE, csrf=True)],
    db: DB,
) -> PreviewOut:
    rows, problems = _read(request, db, session, body.file_id)
    return PreviewOut(
        rows=[PreviewRow(line=r.line, values=r.values, problems=r.problems) for r in rows],
        problems=problems,
    )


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


class WorkbookPreviewOut(BaseModel):
    tables: list[WorkbookTableOut]
    problems: list[str]


@router.post("/capital/import/workbook/preview", response_model=WorkbookPreviewOut)
def preview_real_workbook(
    request: Request,
    body: PreviewIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_PROPOSE, csrf=True)],
    db: DB,
) -> WorkbookPreviewOut:
    """Lecture du classeur réel feuille par feuille (aperçu seul, rien n'est écrit)."""
    row, data = read_own_file(request, db, session.user_id, body.file_id)
    if row.kind != "xlsx":
        raise _refused(415, "import_type_refused", "Un fichier Excel (XLSX) est attendu.")
    try:
        tables, problems = preview_workbook(data, set(_shareholder_keys(db)))
    except Exception as exc:  # XLSX valide mais illisible
        raise _refused(422, "import_unreadable", "Fichier Excel illisible.") from exc
    return WorkbookPreviewOut(
        tables=[
            WorkbookTableOut(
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
            for t in tables
        ],
        problems=problems,
    )


class ImportIn(BaseModel):
    file_id: uuid.UUID
    lines: list[int] = Field(min_length=1, max_length=2000)


class ImportOut(BaseModel):
    created: int
    blocked: int


@router.post("/capital/import", response_model=ImportOut, status_code=201)
def commit_import(
    request: Request,
    body: ImportIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_PROPOSE, csrf=True)],
    db: DB,
) -> ImportOut:
    rows, problems = _read(request, db, session, body.file_id)
    if problems:
        raise _refused(422, "import_file_problem", problems[0])
    selected = {r.line: r for r in rows if r.line in set(body.lines)}
    if set(body.lines) - set(selected):
        raise _refused(422, "import_line_unknown", "Ligne absente du fichier.")
    # Souscriptions d'abord : une libération se rattache à la souscription de son actionnaire.
    ordered = sorted(selected.values(), key=lambda r: (r.values["type"] != "subscription", r.line))
    subscriptions: dict[str, list[uuid.UUID]] = {}
    for sid, mid in db.execute(
        select(CapitalMovement.shareholder_id, CapitalMovement.id).where(
            CapitalMovement.type == "subscription"
        )
    ):
        subscriptions.setdefault(str(sid), []).append(mid)
    created = blocked = 0
    for row in ordered:
        if row.problems:
            raise _refused(422, "import_line_problem", f"Ligne {row.line} : {row.problems[0]}")
        values = dict(row.values)
        if values["type"] == "capital_payment":
            candidates = subscriptions.get(values["shareholder_id"], [])
            if len(candidates) != 1:
                raise _refused(
                    422,
                    "import_line_problem",
                    f"Ligne {row.line} : libération sans souscription unique à rattacher",
                )
            values["subscription_id"] = str(candidates[0])
        try:
            movement_in = MovementIn.model_validate(
                {k: v for k, v in values.items() if v is not None}
            )
        except ValidationError as exc:
            raise _refused(
                422, "import_line_problem", f"Ligne {row.line} : valeur refusée"
            ) from exc
        movement, is_blocked = create_movement(
            request, db, session, movement_in, check_holdings=False
        )
        if movement.type == "subscription":
            subscriptions.setdefault(str(movement.shareholder_id), []).append(movement.id)
        created += 1
        blocked += int(is_blocked)
    record_event(
        db,
        category=Category.BUSINESS,
        action="capital_import.committed",
        actor_id=session.user_id,
        resource_type="file",
        resource_id=body.file_id,
        occurred_at=now(request),
        after={"created": created, "blocked": blocked},
        chain=CHAIN,
    )
    if blocked:
        db.commit()
        alert_blocked(request, db, now(request))
    return ImportOut(created=created, blocked=blocked)
