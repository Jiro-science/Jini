"""Registre du capital : routes (SPEC §3.2, §5.2, §6.B, #84).

- `GET /api/capital` : répartition (actions effectives) pour tout associé ; le registre des
  mouvements en détail pour fondateurs, Président et finance, et seulement ses propres mouvements
  pour un associé extérieur (§3.2, réponse filtrée).
- `POST /api/capital/shareholders` : enregistrer un associé (finance, Président).
- `POST /api/capital/movements` : proposer un mouvement (circuit 5.2, `policies.capital`).
- `POST /api/capital/movements/{id}/validate|reject|oppose` : actions sensibles (RG-22 :
  authentification récente) ; refus et opposition motivés (RG-11).
Chaque action passe aussi dans la chaîne d'audit « capital » ; validation et effet sont ancrés
immédiatement (RG-32). L'effet est constaté par le worker à la fin du délai d'opposition.
"""

import logging
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.amounts import Currency, to_xaf
from jini.capital.holdings import effective_shares, shares_being_sold
from jini.capital.in_kind_models import InKindValuation, TransferApproval
from jini.capital.models import (
    CapitalLineVerification,
    CapitalMovement,
    CapitalMovementEvent,
    CapitalMovementFile,
    Shareholder,
)
from jini.capital.notify import notify
from jini.capital.program_models import FundingRound
from jini.capital.program_routes import decision_effective
from jini.capital.service import (
    CHAIN,
    as_policy,
    current_status,
    events_of,
    holders,
    objection_period,
    positions,
    record,
    shareholder_ranks,
    shareholder_users,
)
from jini.dates import EntryDate, local_day
from jini.db.locks import one_at_a_time
from jini.db.session import db_session
from jini.decisions.models import Decision
from jini.files.models import StoredFile
from jini.identity.models import User
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.integrity.anchoring import founder_emails
from jini.mail import JiniPath, MailSendError, NotificationAction, NotificationTitle
from jini.organisation.models import PersonProfile
from jini.policies import in_kind as in_kind_policy
from jini.policies import rounds as round_policy
from jini.policies import transfers as transfer_policy
from jini.policies.capital import (
    EventKind,
    ObjectionPeriod,
    completes,
    eligible_validators,
    may_amount,
    may_date,
    may_oppose,
    may_propose,
    may_validate,
    objection_until,
)
from jini.reports.models import Report
from jini.reports.status import report_status
from jini.statutes.service import in_force, objection_days, objection_terms

logger = logging.getLogger("jini.capital")

router = APIRouter(tags=["capital"])
DB = Annotated[Session, Depends(db_session, scope="function")]
NOT_FOUND = {"code": "movement_not_found", "message": "Mouvement introuvable."}
MovementType = Literal[
    "subscription",
    "capital_payment",
    "share_transfer",
    "cash_contribution",
    "in_kind_contribution",
    "correction",
]


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _period(request: Request, db: Session) -> ObjectionPeriod:
    return objection_terms(db, request.app.state.settings)


def _reason(value: str) -> str:
    value = " ".join(value.split())
    if len(value) < 3:
        raise ValueError("motif trop court")
    return value


# --- Lecture -----------------------------------------------------------------------------------


class PositionOut(BaseModel):
    shareholder_id: uuid.UUID
    name: str
    # Rang d'enregistrement : couleur stable dans les graphiques.
    rank: int
    shares: int
    percent: Decimal
    # Souscrit, libéré, reste à libérer, prochaine échéance (D41) : seulement dans le détail
    # ou pour sa propre ligne.
    subscribed_xaf: Decimal | None
    paid_xaf: Decimal | None
    remaining_xaf: Decimal | None
    next_due: date | None


class RefusalOut(BaseModel):
    """Qui s'est opposé ou a refusé, et pourquoi : sans cela, la fiche ne dit pas quoi faire."""

    by: str
    reason: str
    at: datetime


class MovementOut(BaseModel):
    id: uuid.UUID
    type: str
    status: str
    shareholder_id: uuid.UUID
    from_shareholder_id: uuid.UUID | None
    subscription_id: uuid.UUID | None
    corrects_id: uuid.UUID | None
    shares: int
    share_class: str | None
    unit_price: Decimal | None
    currency: str
    amount_original: Decimal
    amount_xaf: Decimal
    due_date: date | None
    occurred_on: date
    rationale: str
    proposed_at: datetime
    file_ids: list[uuid.UUID]
    # Ce que la personne connectée peut faire maintenant (la règle reste vérifiée au serveur).
    can_validate: bool
    can_oppose: bool
    # Personne d'éligible pour valider : bloqué (§5.1, alerte envoyée à la proposition).
    blocked: bool
    # Validé : dernier jour pour s'opposer. Suspendu ou refusé : le dernier motif.
    objection_until: datetime | None
    refusal: RefusalOut | None
    # Sa propre ligne effective : à vérifier (D20) ; et badge « contestée » (§4.4).
    mine: bool
    verified_by_me: bool
    contested: bool


class HistoryPoint(BaseModel):
    """Total des actions effectives après chaque effet (graphique d'évolution, §6.B)."""

    at: datetime
    total_shares: int


class CapitalView(BaseModel):
    total_shares: int
    positions: list[PositionOut]
    movements: list[MovementOut]
    detail: bool
    my_shareholder_id: uuid.UUID | None
    objection_days: int
    history: list[HistoryPoint]


def _names(db: Session, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    rows = db.execute(
        select(PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name).where(
            PersonProfile.user_id.in_(user_ids)
        )
    ).all()
    return {user_id: f"{given} {family}" for user_id, given, family in rows}


@router.get("/capital", response_model=CapitalView)
def capital(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ_OWN)],
    db: DB,
) -> CapitalView:
    instant, period = now(request), _period(request, db)
    roles = roles_of(db, session.user_id, instant)
    detail = Permission.CAPITAL_READ in effective_permissions(
        roles, session.amr, session.passkey_count
    )
    users = shareholder_users(db)
    mine = next((sid for sid, uid in users.items() if uid == session.user_id), None)
    rows = list(db.scalars(select(CapitalMovement).order_by(CapitalMovement.proposed_at.desc())))
    events = events_of(db, [row.id for row in rows])
    statuses = {row.id: current_status(row, events[row.id], instant, period) for row in rows}
    lines = positions(rows, statuses)
    total = sum(max(p.shares, 0) for p in lines.values())
    names = _names(db, set(users.values()))
    role_holders = holders(db, instant)
    verified = set(
        db.scalars(
            select(CapitalLineVerification.movement_id).where(
                CapitalLineVerification.user_id == session.user_id
            )
        )
    )
    contested = {
        object_id
        for report_id, object_id in db.execute(select(Report.id, Report.object_id))
        if report_status(db, report_id).value in ("open", "under_review")
    }
    files: dict[uuid.UUID, list[uuid.UUID]] = {}
    for movement_id, file_id in db.execute(
        select(CapitalMovementFile.movement_id, CapitalMovementFile.file_id)
    ):
        files.setdefault(movement_id, []).append(file_id)

    refusals = {
        event.movement_id: event
        for event in db.scalars(
            select(CapitalMovementEvent)
            .where(CapitalMovementEvent.kind.in_(["opposed", "rejected"]))
            .order_by(CapitalMovementEvent.occurred_at)
        )
        if statuses[event.movement_id].value in ("suspended", "rejected")
    }
    names |= _names(db, {e.actor_id for e in refusals.values() if e.actor_id})

    ranks = shareholder_ranks(db)
    positions_out = []
    for shareholder_id, line in sorted(lines.items(), key=lambda item: -item[1].shares):
        if line.shares <= 0 and line.subscribed_xaf == 0:
            continue
        own = shareholder_id == mine
        positions_out.append(
            PositionOut(
                shareholder_id=shareholder_id,
                name=names.get(users[shareholder_id], ""),
                rank=ranks[shareholder_id],
                shares=line.shares,
                percent=(
                    (Decimal(line.shares) * 100 / total).quantize(Decimal("0.01"))
                    if total
                    else Decimal(0)
                ),
                subscribed_xaf=line.subscribed_xaf if detail or own else None,
                paid_xaf=line.paid_xaf if detail or own else None,
                remaining_xaf=line.remaining_xaf if detail or own else None,
                next_due=line.next_due if detail or own else None,
            )
        )

    movements_out = []
    for row in rows:
        if not detail and mine not in (row.shareholder_id, row.from_shareholder_id):
            continue
        policy = as_policy(row, users, events[row.id])
        refusal = refusals.get(row.id)
        movements_out.append(
            MovementOut(
                id=row.id,
                type=row.type,
                status=statuses[row.id].value,
                shareholder_id=row.shareholder_id,
                from_shareholder_id=row.from_shareholder_id,
                subscription_id=row.subscription_id,
                corrects_id=row.corrects_id,
                shares=row.shares,
                share_class=row.share_class,
                unit_price=row.unit_price,
                currency=row.currency,
                amount_original=row.amount_original,
                amount_xaf=row.amount_xaf,
                due_date=row.due_date,
                occurred_on=row.occurred_on,
                rationale=row.rationale,
                proposed_at=row.proposed_at,
                file_ids=files.get(row.id, []) if detail or mine == row.shareholder_id else [],
                can_validate=detail
                and may_validate(session.user_id, policy, role_holders, instant, period).allowed,
                can_oppose=may_oppose(
                    session.user_id, policy, role_holders, instant, period
                ).allowed,
                blocked=statuses[row.id].value == "proposed"
                and not eligible_validators(policy, role_holders),
                objection_until=objection_until(policy, instant, period),
                refusal=RefusalOut(
                    by=names.get(refusal.actor_id, "") if refusal.actor_id else "",
                    reason=refusal.reason or "",
                    at=refusal.occurred_at,
                )
                if refusal
                else None,
                mine=mine is not None and mine in (row.shareholder_id, row.from_shareholder_id),
                verified_by_me=row.id in verified,
                contested=row.id in contested,
            )
        )
    # Évolution : chaque effet ajoute ses actions (une cession ne change pas le total).
    effects = sorted(
        (
            (event.at, row)
            for row in rows
            for event in events[row.id]
            if event.kind is EventKind.EFFECTIVE
        ),
        key=lambda item: item[0],
    )
    running, history = 0, []
    for at, row in effects:
        if row.type != "share_transfer":
            running += row.shares
        history.append(HistoryPoint(at=at, total_shares=running))
    return CapitalView(
        history=history,
        total_shares=total,
        positions=positions_out,
        movements=movements_out,
        detail=detail,
        my_shareholder_id=mine,
        objection_days=objection_days(db, request.app.state.settings),
    )


# --- Associés ------------------------------------------------------------------------------


class ShareholderIn(BaseModel):
    user_id: uuid.UUID
    kind: Literal["founder", "external_shareholder"]


class ShareholderOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    kind: str


class Candidate(BaseModel):
    user_id: uuid.UUID
    name: str
    shareholder_id: uuid.UUID | None
    # Prix fondateur d'une levée (RG-08) : dit seulement à qui propose un mouvement.
    kind: str | None = None


class CandidateList(BaseModel):
    people: list[Candidate]


@router.get("/capital/people", response_model=CandidateList)
def people(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_READ)],
    db: DB,
) -> CandidateList:
    """Comptes actifs, avec leur fiche d'associé s'ils en ont une (pré-remplissage, §4.6)."""
    users = {uid: sid for sid, uid in shareholder_users(db).items()}
    active = set(db.scalars(select(User.id).where(User.status == "active")))
    names = _names(db, active)
    permissions = effective_permissions(
        roles_of(db, session.user_id, now(request)), session.amr, session.passkey_count
    )
    kinds: dict[uuid.UUID, str] = {}
    if Permission.CAPITAL_PROPOSE in permissions:
        kinds = {
            r.user_id: r.kind for r in db.execute(select(Shareholder.user_id, Shareholder.kind))
        }
    return CandidateList(
        people=sorted(
            (
                Candidate(user_id=u, name=n, shareholder_id=users.get(u), kind=kinds.get(u))
                for u, n in names.items()
            ),
            key=lambda c: c.name.lower(),
        )
    )


@router.post("/capital/shareholders", response_model=ShareholderOut, status_code=201)
def register_shareholder(
    request: Request,
    body: ShareholderIn,
    session: Annotated[CurrentSession, requires(Permission.SHAREHOLDERS_REGISTER, csrf=True)],
    db: DB,
) -> ShareholderOut:
    user = db.get(User, body.user_id)
    if user is None or user.status != "active":
        raise _refused(404, "user_not_found", "Compte introuvable.")
    if db.scalar(select(Shareholder.id).where(Shareholder.user_id == body.user_id)):
        raise _refused(409, "shareholder_exists", "Cette personne est déjà associée.")
    instant = now(request)
    row = Shareholder(
        user_id=body.user_id,
        kind=body.kind,
        registered_by=session.user_id,
        registered_at=instant,
    )
    db.add(row)
    db.flush()
    record_event(
        db,
        category=Category.BUSINESS,
        action="shareholder.registered",
        actor_id=session.user_id,
        resource_type="shareholder",
        resource_id=row.id,
        occurred_at=instant,
        after={"user_id": body.user_id, "kind": body.kind},
        context=_context(request),
        chain=CHAIN,
    )
    return ShareholderOut(id=row.id, user_id=row.user_id, kind=row.kind)


# --- Mouvements --------------------------------------------------------------------------------


class MovementIn(BaseModel):
    type: MovementType
    shareholder_id: uuid.UUID
    from_shareholder_id: uuid.UUID | None = None
    subscription_id: uuid.UUID | None = None
    corrects_id: uuid.UUID | None = None
    # Levée de rattachement d'une souscription : le prix doit être celui de la levée (RG-08).
    funding_round_id: uuid.UUID | None = None
    shares: int = Field(ge=-(10**12), le=10**12)
    share_class: str | None = Field(default=None, max_length=32)
    unit_price: Decimal | None = Field(default=None, ge=0, max_digits=20, decimal_places=2)
    currency: Currency
    amount_original: Decimal = Field(ge=0, max_digits=20, decimal_places=2)
    due_date: EntryDate | None = None
    occurred_on: EntryDate
    rationale: str = Field(max_length=500)
    file_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    # Apport en nature valorisé par accord unanime : la décision qui le constate (§6.B).
    valuation_decision_id: uuid.UUID | None = None
    # Cession : la décision d'agrément ou d'accord, si les statuts en exigent une.
    approval_decision_id: uuid.UUID | None = None

    @field_validator("rationale")
    @classmethod
    def _rationale(cls, value: str) -> str:
        return _reason(value)

    @field_validator("file_ids")
    @classmethod
    def _files(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        """Une même pièce choisie deux fois n'est jointe qu'une fois."""
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def _shape(self) -> "MovementIn":
        """Mêmes règles que les contraintes de la base, avec un message clair."""
        kind = self.type
        if (kind == "capital_payment") != (self.subscription_id is not None):
            raise ValueError("une libération est rattachée à une souscription (RG-34)")
        if (kind == "share_transfer") != (self.from_shareholder_id is not None):
            raise ValueError("une cession désigne le cédant")
        if (kind == "correction") != (self.corrects_id is not None):
            raise ValueError("une correction désigne le mouvement corrigé")
        if kind == "capital_payment" and self.shares != 0:
            raise ValueError("une libération ne porte pas d'actions")
        if kind not in ("capital_payment", "correction") and self.shares <= 0:
            raise ValueError("nombre d'actions positif attendu")
        if kind == "share_transfer" and self.from_shareholder_id == self.shareholder_id:
            raise ValueError("cédant et acquéreur doivent être différents")
        if self.due_date is not None and kind != "subscription":
            raise ValueError("seule une souscription a une échéance de libération")
        if self.valuation_decision_id is not None and kind != "in_kind_contribution":
            raise ValueError("seul un apport en nature porte une décision de valorisation")
        if self.approval_decision_id is not None and kind != "share_transfer":
            raise ValueError("seule une cession porte une décision d'agrément")
        return self


class MovementCreated(BaseModel):
    id: uuid.UUID
    blocked: bool


def create_movement(
    request: Request,
    db: Session,
    session: CurrentSession,
    body: MovementIn,
    *,
    check_holdings: bool = True,
) -> tuple[CapitalMovement, bool]:
    """Proposer un mouvement (circuit 5.2) : mêmes contrôles pour une saisie et un import.
    Renvoie le mouvement et s'il est bloqué (personne d'éligible pour valider)."""
    instant = now(request)
    dated = may_date(body.occurred_on, local_day(instant))
    if not dated.allowed:
        raise _refused(422, "movement_in_future", dated.reason or "Refusé.")
    users = shareholder_users(db)
    for shareholder in (body.shareholder_id, body.from_shareholder_id):
        if shareholder is not None and shareholder not in users:
            raise _refused(422, "shareholder_unknown", "Associé inconnu.")
    for linked, expected in ((body.subscription_id, "subscription"), (body.corrects_id, None)):
        if linked is None:
            continue
        target = db.get(CapitalMovement, linked)
        if target is None or (expected and target.type != expected):
            raise _refused(422, "movement_link_invalid", "Mouvement lié introuvable.")
        if expected and target.shareholder_id != body.shareholder_id:
            raise _refused(422, "movement_link_invalid", "Souscription d'un autre associé.")
    # Une cession ne porte que sur des actions effectives du cédant (pas de ligne négative).
    # L'import de l'historique en est dispensé : ses souscriptions ne sont pas encore effectives.
    if check_holdings and body.type == "share_transfer" and body.from_shareholder_id is not None:
        # Deux cessions proposées au même instant se suivent.
        one_at_a_time(db, "capital_seller", body.from_shareholder_id)
        held = effective_shares(db, users[body.from_shareholder_id])
        pending = shares_being_sold(db, body.from_shareholder_id)
        if held >= body.shares > held - pending:
            raise _refused(
                422,
                "shares_already_being_sold",
                f"Une cession en cours porte déjà sur {pending} actions du cédant : "
                f"il en reste {max(held - pending, 0)} à céder.",
            )
        if body.shares > held:
            raise _refused(
                422, "insufficient_shares", "Le cédant ne détient pas assez d'actions effectives."
            )
    if body.funding_round_id is not None:
        funding = db.get(FundingRound, body.funding_round_id)
        holder = db.get(Shareholder, body.shareholder_id)
        if funding is None or holder is None:
            raise _refused(422, "funding_round_not_found", "Levée introuvable.")
        terms = round_policy.Round(funding.reference_price, funding.founder_price)
        if body.unit_price is None and body.type == "subscription":
            # RG-07 : sans prix saisi, celui de la levée applicable est copié.
            body.unit_price = round_policy.price_for(terms, holder.kind)
        price_check = round_policy.may_link(terms, holder.kind, body.type, body.unit_price)
        if not price_check.allowed:
            raise _refused(422, "funding_round_price", price_check.reason or "Refusé.")
        if body.currency is not Currency.XAF:
            raise _refused(
                422,
                "movement_round_currency",
                "Le prix de la levée est en XAF : le montant aussi.",
            )
    priced = may_amount(body.type, body.shares, body.unit_price, body.amount_original)
    if not priced.allowed:
        raise _refused(422, "movement_amount_mismatch", priced.reason or "Refusé.")
    # Justificatifs : seulement ses propres fichiers (périmètre, #21).
    owned = set(
        db.scalars(
            select(StoredFile.id).where(
                StoredFile.id.in_(body.file_ids), StoredFile.uploaded_by == session.user_id
            )
        )
    )
    if owned != set(body.file_ids):
        raise _refused(422, "file_not_found", "Justificatif introuvable.")

    involved = frozenset(
        users[s] for s in (body.shareholder_id, body.from_shareholder_id) if s is not None
    )
    role_holders = holders(db, instant)
    decision = may_propose(session.user_id, involved, role_holders)
    if not decision.allowed:
        raise _refused(403, "capital_propose_refused", decision.reason or "Refusé.")

    row = CapitalMovement(
        type=body.type,
        shareholder_id=body.shareholder_id,
        from_shareholder_id=body.from_shareholder_id,
        subscription_id=body.subscription_id,
        corrects_id=body.corrects_id,
        funding_round_id=body.funding_round_id,
        shares=body.shares,
        share_class=body.share_class,
        unit_price=body.unit_price,
        currency=body.currency.value,
        amount_original=body.amount_original,
        amount_xaf=to_xaf(body.amount_original, body.currency),
        due_date=body.due_date,
        occurred_on=body.occurred_on,
        rationale=body.rationale,
        proposed_by=session.user_id,
        proposed_at=instant,
    )
    db.add(row)
    db.flush()
    for file_id in body.file_ids:
        db.add(CapitalMovementFile(movement_id=row.id, file_id=file_id))
    record_event(
        db,
        category=Category.BUSINESS,
        action="capital_movement.proposed",
        actor_id=session.user_id,
        resource_type="capital_movement",
        resource_id=row.id,
        occurred_at=instant,
        after={"type": row.type, "shares": row.shares, "amount_xaf": row.amount_xaf},
        rationale=row.rationale,
        context=_context(request),
        chain=CHAIN,
    )
    return row, not eligible_validators(as_policy(row, users, []), role_holders)


def _in_kind_valuation(request: Request, db: Session, body: MovementIn) -> str | None:
    """Apport en nature saisi : méthode statutaire en vigueur et sa preuve (policies.in_kind).
    L'import de l'historique passe par d'autres routes : la valeur y est déjà constatée."""
    if body.type != "in_kind_contribution":
        return None
    values = in_force(db, now(request), objection_period(1))
    method = values["in_kind_valuation"].value if "in_kind_valuation" in values else None
    effective: bool | None = None
    if body.valuation_decision_id is not None:
        decision = db.get(Decision, body.valuation_decision_id)
        effective = decision is not None and decision_effective(db, decision, now(request))
    check = in_kind_policy.may_value(method, effective, len(body.file_ids))
    if not check.allowed:
        raise _refused(422, "in_kind_valuation_refused", check.reason or "Refusé.")
    return method


def _effective_decision(
    request: Request, db: Session, decision_id: uuid.UUID | None
) -> bool | None:
    if decision_id is None:
        return None
    decision = db.get(Decision, decision_id)
    return decision is not None and decision_effective(db, decision, now(request))


def _transfer_rules(request: Request, db: Session, body: MovementIn) -> None:
    """Cession saisie : libre sauf ce que prévoient les statuts en vigueur (policies.transfers)."""
    if body.type != "share_transfer":
        return
    values = in_force(db, now(request), objection_period(1))

    def value(key: str) -> str | None:
        return values[key].value if key in values else None

    end = value("inalienability_end")
    rules = transfer_policy.Rules(
        between=value("transfer_between_shareholders"),
        inalienability_end=date.fromisoformat(end) if end else None,
        third_party_majority=value("third_party_approval_majority"),
        pact=value("buyer_joins_pact"),
    )
    buyer = db.get(Shareholder, body.shareholder_id)
    held = effective_shares(db, buyer.user_id) if buyer else 0
    check = transfer_policy.may_transfer(
        rules,
        transfer_policy.Transfer(
            on=body.occurred_on,
            buyer_is_shareholder=held > 0,
            decision_effective=_effective_decision(request, db, body.approval_decision_id),
            files=len(body.file_ids),
        ),
    )
    if not check.allowed:
        raise _refused(422, "transfer_refused", check.reason or "Refusé.")


@router.post("/capital/movements", response_model=MovementCreated, status_code=201)
def propose(
    request: Request,
    body: MovementIn,
    session: Annotated[CurrentSession, requires(Permission.CAPITAL_PROPOSE, csrf=True)],
    db: DB,
) -> MovementCreated:
    valuation = _in_kind_valuation(request, db, body)
    _transfer_rules(request, db, body)
    row, blocked = create_movement(request, db, session, body)
    if body.type == "share_transfer" and body.approval_decision_id is not None:
        db.add(TransferApproval(movement_id=row.id, decision_id=body.approval_decision_id))
    if valuation is not None:
        db.add(
            InKindValuation(
                movement_id=row.id, method=valuation, decision_id=body.valuation_decision_id
            )
        )
    db.commit()
    if blocked:
        # §5.1 : personne d'éligible → blocage et alerte, jamais de validation automatique.
        alert_blocked(request, db, now(request))
    else:
        policy = as_policy(row, shareholder_users(db), [])
        notify(
            db,
            request.app.state.mail_sender,
            eligible_validators(policy, holders(db, now(request))),
            NotificationTitle.CAPITAL_TO_VALIDATE,
        )
    return MovementCreated(id=row.id, blocked=blocked)


def alert_blocked(request: Request, db: Session, at: datetime) -> None:
    recipients = founder_emails(db, at)
    if not recipients:
        logger.error("Mouvement de capital bloqué, aucun fondateur à alerter")
        return
    try:
        request.app.state.mail_sender.send(
            tuple(recipients),
            NotificationAction(NotificationTitle.CAPITAL_BLOCKED, JiniPath("/capital/registre")),
        )
    except MailSendError:
        logger.exception("Alerte de blocage non envoyée")


class ReasonIn(BaseModel):
    reason: str = Field(max_length=500)

    @field_validator("reason")
    @classmethod
    def _check(cls, value: str) -> str:
        return _reason(value)


class ActionOut(BaseModel):
    id: uuid.UUID
    status: str


def _movement(db: Session, movement_id: uuid.UUID) -> CapitalMovement:
    # Verrou consultatif : deux actions simultanées sur le même mouvement se suivent (la table
    # est en ajout seul : pas de SELECT FOR UPDATE sans droit UPDATE).
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.capital.{movement_id}"},
    )
    row = db.get(CapitalMovement, movement_id)
    if row is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return row


def _act(
    request: Request,
    db: Session,
    session: CurrentSession,
    movement_id: uuid.UUID,
    kind: EventKind,
    reason: str | None,
) -> ActionOut:
    instant, period = now(request), _period(request, db)
    row = _movement(db, movement_id)
    users = shareholder_users(db)
    events = events_of(db, [row.id])[row.id]
    policy = as_policy(row, users, events)
    role_holders = holders(db, instant)
    check = may_oppose if kind is EventKind.OPPOSED else may_validate
    decision = check(session.user_id, policy, role_holders, instant, period)
    if not decision.allowed:
        raise _refused(403, f"capital_{kind.value}_refused", decision.reason or "Refusé.")
    # Circuit réglable : une validation qui n'est pas la dernière exigée est un visa.
    if kind is EventKind.VALIDATED and not completes(policy, role_holders, session.user_id):
        kind = EventKind.ENDORSED
    record(
        db, row, kind, actor=session.user_id, at=instant, reason=reason, context=_context(request)
    )
    db.flush()
    if kind is EventKind.VALIDATED:
        db.commit()
        notify(
            db,
            request.app.state.mail_sender,
            role_holders.founders,
            NotificationTitle.CAPITAL_OBJECTION_OPEN,
        )
    events = events_of(db, [row.id])[row.id]
    return ActionOut(id=row.id, status=current_status(row, events, instant, period).value)


@router.post("/capital/movements/{movement_id}/validate", response_model=ActionOut)
def validate(
    request: Request,
    movement_id: uuid.UUID,
    session: Annotated[
        CurrentSession, requires(Permission.CAPITAL_VALIDATE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ActionOut:
    return _act(request, db, session, movement_id, EventKind.VALIDATED, None)


@router.post("/capital/movements/{movement_id}/reject", response_model=ActionOut)
def reject(
    request: Request,
    movement_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[
        CurrentSession, requires(Permission.CAPITAL_VALIDATE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ActionOut:
    return _act(request, db, session, movement_id, EventKind.REJECTED, body.reason)


@router.post("/capital/movements/{movement_id}/oppose", response_model=ActionOut)
def oppose(
    request: Request,
    movement_id: uuid.UUID,
    body: ReasonIn,
    session: Annotated[
        CurrentSession, requires(Permission.CAPITAL_OPPOSE, csrf=True, recent_auth=True)
    ],
    db: DB,
) -> ActionOut:
    return _act(request, db, session, movement_id, EventKind.OPPOSED, body.reason)
