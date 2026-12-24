"""Export Excel chiffré du registre du capital (SPEC §6.B).

- Réservé aux **fondateurs** (`capital.export`), action sensible : authentification récente.
- **Vrai chiffrement Excel** (ECMA-376, chiffrement « agile ») par mot de passe, choisi à
  l'export par le fondateur : jamais stocké, journalisé ni renvoyé. Le chiffrement vient d'une
  bibliothèque éprouvée (`msoffcrypto-tool`), Jini n'en fabrique pas.
- Auteur et date dans le fichier ; audité (chaîne « capital ») et **ancré immédiatement** ;
  aucun envoi par mail : le fichier est téléchargé, sans cache.
- Contenu : répartition (actions effectives) et mouvements avec leur statut. Les textes sont
  écrits comme textes (jamais interprétés comme formules).
"""

import io
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

import openpyxl
from fastapi import APIRouter, Depends, Request
from msoffcrypto.format.ooxml import OOXMLFile
from openpyxl.worksheet.worksheet import Worksheet
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.models import CapitalMovement, Shareholder
from jini.capital.service import CHAIN, current_status, events_of, objection_period, positions
from jini.db.session import db_session
from jini.http.file_response import EncryptedWorkbookResponse
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.integrity.anchoring import request_anchor
from jini.organisation.models import PersonProfile
from jini.statutes.service import objection_days

router = APIRouter(tags=["capital"])
DB = Annotated[Session, Depends(db_session, scope="function")]

TYPES = {
    "subscription": "Souscription",
    "capital_payment": "Libération",
    "share_transfer": "Cession",
    "cash_contribution": "Apport en numéraire",
    "in_kind_contribution": "Apport en nature",
    "correction": "Correction",
}
STATUSES = {
    "proposed": "Proposé",
    "rejected": "Refusé",
    "validated": "Validé, délai d'opposition en cours",
    "suspended": "Suspendu",
    "cancelled": "Annulé",
    "effective": "Effectif",
}
KINDS = {"founder": "Fondateur", "external_shareholder": "Associé"}


class ExportIn(BaseModel):
    # Phrase de passe d'au moins 12 caractères, transmise une seule fois (jamais conservée).
    password: str = Field(min_length=12, max_length=128)


def _row(sheet: Worksheet, values: list[object]) -> None:
    sheet.append(values)
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"  # texte, jamais formule


def build_workbook(db: Session, author: str, at: datetime, period_days: int) -> bytes:
    period = objection_period(period_days)
    rows = list(db.scalars(select(CapitalMovement).order_by(CapitalMovement.occurred_on)))
    events = events_of(db, [r.id for r in rows])
    statuses = {r.id: current_status(r, events[r.id], at, period) for r in rows}
    lines = positions(rows, statuses)
    holders = {s.id: s for s in db.scalars(select(Shareholder))}
    names = {
        user_id: f"{given} {family}"
        for user_id, given, family in db.execute(
            select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name)
        )
    }

    def name(shareholder_id: uuid.UUID | None) -> str:
        holder = holders.get(shareholder_id) if shareholder_id else None
        return names.get(holder.user_id, "") if holder else ""

    book = openpyxl.Workbook()
    info = book.active
    if not isinstance(info, Worksheet):
        raise RuntimeError("Classeur sans feuille active")
    info.title = "Export"
    _row(info, ["Registre du capital", ""])
    _row(info, ["Exporté par", author])
    _row(info, ["Le (UTC)", at.strftime("%d/%m/%Y %H:%M")])
    _row(info, ["Source", "Jini : mouvements effectifs seulement dans la répartition"])

    split = book.create_sheet("Répartition")
    _row(split, ["Associé", "Qualité", "Actions", "Part (%)", "Souscrit", "Libéré", "Reste"])
    total = sum(max(p.shares, 0) for p in lines.values())
    for shareholder_id, position in sorted(lines.items(), key=lambda item: -item[1].shares):
        holder = holders.get(shareholder_id)
        percent = (
            (Decimal(max(position.shares, 0)) * 100 / total).quantize(Decimal("0.01"))
            if total
            else Decimal(0)
        )
        _row(
            split,
            [
                name(shareholder_id),
                KINDS.get(holder.kind, "") if holder else "",
                position.shares,
                float(percent),
                int(position.subscribed_xaf),
                int(position.paid_xaf),
                int(position.remaining_xaf),
            ],
        )

    movements = book.create_sheet("Mouvements")
    _row(
        movements,
        ["Date", "Type", "Associé", "Cédant", "Actions", "Montant (XAF)", "Statut"],
    )
    for row in rows:
        _row(
            movements,
            [
                row.occurred_on.strftime("%d/%m/%Y"),
                TYPES.get(row.type, row.type),
                name(row.shareholder_id),
                name(row.from_shareholder_id) if row.from_shareholder_id else "",
                row.shares,
                int(row.amount_xaf),
                STATUSES.get(statuses[row.id].value, ""),
            ],
        )
    plain = io.BytesIO()
    book.save(plain)
    plain.seek(0)
    return plain.getvalue()


def encrypt(plain: bytes, password: str) -> bytes:
    out = io.BytesIO()
    OOXMLFile(io.BytesIO(plain)).encrypt(password, out)
    return out.getvalue()


@router.post("/capital/export", response_class=EncryptedWorkbookResponse)
def export(
    request: Request,
    body: ExportIn,
    session: Annotated[
        CurrentSession, requires(Permission.CAPITAL_EXPORT, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> EncryptedWorkbookResponse:
    instant = now(request)
    profile = db.execute(
        select(PersonProfile.given_name, PersonProfile.family_name).where(
            PersonProfile.user_id == session.user_id
        )
    ).first()
    author = f"{profile[0]} {profile[1]}" if profile else ""
    plain = build_workbook(db, author, instant, objection_days(db, request.app.state.settings))
    content = encrypt(plain, body.password)
    record_event(
        db,
        category=Category.BUSINESS,
        action="capital.exported",
        actor_id=session.user_id,
        resource_type="capital_register",
        resource_id=None,
        occurred_at=instant,
        context=Context(
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        ),
        chain=CHAIN,
    )
    request_anchor(db, "capital.exported", instant)
    db.commit()
    filename = f"jini-registre-{instant:%Y%m%d-%H%M}.xlsx"
    return EncryptedWorkbookResponse(
        content=content,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
