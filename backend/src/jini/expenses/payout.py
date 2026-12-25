"""Moyen de remboursement des notes de frais : RIB ou mobile money (SPEC §6.C, ADR-0034).

- L'employé saisit le sien (décision du porteur, 17 novembre 2026) ; modification avec
  ré-authentification récente, et mail à l'employé et à la finance : un détournement de session
  qui changerait le RIB se voit aussitôt.
- L'employé n'en revoit que la fin ; la finance seule le voit en entier, pour une note de frais
  à rembourser, et chaque consultation est inscrite au journal d'audit (sans le RIB).
"""

import logging
import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.notify import notify
from jini.capital.service import holders
from jini.company_settings.service import current as current_settings
from jini.db.session import db_session
from jini.expenses.models import Expense, PayoutMethod
from jini.expenses.service import as_policy, circuit_for, events_of, payments_of, threshold
from jini.identity.permissions import Permission, requires
from jini.identity.sessions import CurrentSession, now
from jini.mail import NotificationTitle
from jini.policies import expenses as expense_policy

logger = logging.getLogger(__name__)
router = APIRouter(tags=["expenses"])
DB = Annotated[Session, Depends(db_session, scope="function")]

_RIB_NOISE = re.compile(r"[\s\-.]")
_PHONE_NOISE = re.compile(r"[\s\-.()]")


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def normalize_rib(value: str) -> str:
    """RIB de la zone CEMAC : 23 caractères (banque, guichet, compte, clé), sans espaces."""
    rib = _RIB_NOISE.sub("", value).upper()
    if not re.fullmatch(r"[A-Z0-9]{23}", rib):
        raise ValueError("RIB attendu : 23 caractères (banque, guichet, compte, clé)")
    return rib


def normalize_phone(value: str) -> str:
    """Numéro gabonais au format international : +241 suivi de 8 ou 9 chiffres."""
    digits = _PHONE_NOISE.sub("", value)
    if digits.startswith("+241"):
        digits = digits[4:]
    elif digits.startswith("00241"):
        digits = digits[5:]
    if not re.fullmatch(r"[0-9]{8,9}", digits):
        raise ValueError("Numéro attendu : +241 suivi de 8 ou 9 chiffres")
    return f"+241{digits}"


class PayoutIn(BaseModel):
    kind: Literal["bank", "mobile_money"]
    holder: str = Field(max_length=140)
    rib: str | None = Field(default=None, max_length=40)
    operator: Literal["airtel", "moov"] | None = None
    phone: str | None = Field(default=None, max_length=24)

    @field_validator("holder")
    @classmethod
    def _holder(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("titulaire trop court")
        return value

    @model_validator(mode="after")
    def _complete(self) -> "PayoutIn":
        if self.kind == "bank":
            if not self.rib or self.operator or self.phone:
                raise ValueError("Virement : le RIB seul")
            self.rib = normalize_rib(self.rib)
        else:
            if not self.operator or not self.phone or self.rib:
                raise ValueError("Mobile money : l'opérateur et le numéro")
            self.phone = normalize_phone(self.phone)
        return self


class OwnPayoutOut(BaseModel):
    """Ce que l'employé revoit : la fin seulement (un écran regardé par-dessus l'épaule, une
    session détournée ne livrent pas le RIB entier)."""

    kind: str
    holder: str
    operator: str | None
    ending: str
    recorded_at: datetime


class OwnPayoutView(BaseModel):
    payout: OwnPayoutOut | None


class PayoutOut(BaseModel):
    """Pour la finance seule : de quoi rembourser."""

    kind: str
    holder: str
    rib: str | None
    operator: str | None
    phone: str | None
    recorded_at: datetime


def current_of(db: Session, user_id: uuid.UUID) -> PayoutMethod | None:
    return db.scalar(
        select(PayoutMethod)
        .where(PayoutMethod.user_id == user_id)
        .order_by(PayoutMethod.recorded_at.desc(), PayoutMethod.id.desc())
        .limit(1)
    )


def _own(row: PayoutMethod | None) -> OwnPayoutView:
    if row is None:
        return OwnPayoutView(payout=None)
    full = row.rib if row.kind == "bank" else row.phone
    return OwnPayoutView(
        payout=OwnPayoutOut(
            kind=row.kind,
            holder=row.holder,
            operator=row.operator,
            ending=(full or "")[-4:],
            recorded_at=row.recorded_at,
        )
    )


@router.get("/me/payout-method", response_model=OwnPayoutView)
def read_own(
    session: Annotated[CurrentSession, requires(Permission.PAYOUT_OWN)],
    db: DB,
) -> OwnPayoutView:
    return _own(current_of(db, session.user_id))


@router.post("/me/payout-method", response_model=OwnPayoutView, status_code=201)
def record_own(
    request: Request,
    body: PayoutIn,
    session: Annotated[
        CurrentSession, requires(Permission.PAYOUT_OWN, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> OwnPayoutView:
    instant = now(request)
    row = PayoutMethod(
        user_id=session.user_id,
        kind=body.kind,
        holder=body.holder,
        rib=body.rib,
        operator=body.operator,
        phone=body.phone,
        recorded_at=instant,
    )
    db.add(row)
    db.flush()
    # Journal : le fait et le type, jamais le RIB ni le numéro.
    record_event(
        db,
        category=Category.SECURITY,
        action="payout_method.recorded",
        actor_id=session.user_id,
        resource_type="payout_method",
        resource_id=row.id,
        occurred_at=instant,
        after={"kind": body.kind},
        context=_context(request),
    )
    db.commit()
    notify(
        db,
        request.app.state.mail_sender,
        {session.user_id} | holders(db, instant).finance,
        NotificationTitle.PAYOUT_CHANGED,
    )
    return _own(row)


@router.get("/expenses/{expense_id}/payout-method", response_model=PayoutOut)
def read_for_expense(
    request: Request,
    expense_id: uuid.UUID,
    session: Annotated[CurrentSession, requires(Permission.PAYOUT_READ)],
    db: DB,
) -> PayoutOut:
    """Moyen de remboursement de l'auteur d'une note de frais (avancée par un employé)."""
    instant = now(request)
    expense = db.scalar(select(Expense).where(Expense.id == expense_id))
    if expense is None or expense.paid_by != "employee":
        raise _refused(404, "expense_not_found", "Note de frais introuvable.")
    # Avance ou remboursement pour un collègue : c'est lui qu'on paie.
    paid_person = expense.beneficiary_id or expense.author_id
    if session.user_id in (expense.author_id, paid_person):
        # Jamais pour soi-même : on ne se rembourse pas (même règle que le paiement).
        raise _refused(403, "payout_own_expense", "Remboursement de sa propre dépense refusé.")
    # Minimisation (audit F6) : le RIB ne s'ouvre que pour une note de frais que cette personne
    # peut payer maintenant (approuvée, pas encore payée ni annulée), jamais pour l'historique.
    current = as_policy(expense, events_of(db, [expense.id])[expense.id])
    circuit = circuit_for(db, expense.department_id, instant)
    payment = payments_of(db, [expense.id]).get(expense.id)
    limit = threshold(current_settings(request, db))
    settled = payment.kind if payment else None
    if not expense_policy.may_settle(session.user_id, current, circuit, limit, settled).allowed:
        raise _refused(409, "payout_not_payable", "Cette note de frais n'est pas à payer.")
    row = current_of(db, paid_person)
    if row is None:
        raise _refused(404, "payout_missing", "Aucun moyen de remboursement saisi.")
    record_event(
        db,
        category=Category.SECURITY,
        action="payout_method.read",
        actor_id=session.user_id,
        resource_type="expense",
        resource_id=expense.id,
        occurred_at=instant,
        after={"payout_method_id": row.id},
        context=_context(request),
    )
    db.commit()
    return PayoutOut(
        kind=row.kind,
        holder=row.holder,
        rib=row.rib,
        operator=row.operator,
        phone=row.phone,
        recorded_at=row.recorded_at,
    )
