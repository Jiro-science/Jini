"""Demandes de dépense : lecture en un nombre fixe de requêtes, engagé, suivi du worker."""

import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Engine, Select, exists, or_, select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.capital.notify import notify
from jini.capital.service import holders
from jini.dates import local_day
from jini.expense_requests.models import (
    ExpenseRequest,
    ExpenseRequestEvent,
    ExpenseRequestFile,
    ExpenseRequestInstallment,
    ExpenseRequestReminder,
    ExternalPayee,
    ExternalPayeeEvent,
    ExternalPayeeMethod,
)
from jini.expenses.models import Expense, ExpenseEvent, ExpenseFile, ExpensePayment
from jini.expenses.service import (
    CHAIN,
    circuits_for,
    corrected,
    corrections_of,
    departments_of,
    heads_of,
    threshold,
)
from jini.identity.permissions import Permission, effective_permissions, roles_of
from jini.identity.sessions import CurrentSession
from jini.mail import JiniPath, MailSender, NotificationTitle
from jini.policies import expense_requests as policy
from jini.policies import expenses as expense_policy

PATH = JiniPath("/expenses")


@dataclass(frozen=True)
class Linked:
    """Une dépense liée à la demande, son paiement et le montant qui compte."""

    row: Expense
    payment: ExpensePayment | None
    amount_xaf: Decimal
    files: int
    withdrawn: bool

    @property
    def settled(self) -> str | None:
        if self.withdrawn:
            return "cancelled"
        return self.payment.kind if self.payment else None


@dataclass
class State:
    row: ExpenseRequest
    circuit: expense_policy.Circuit
    limit: Decimal | None
    events: list[ExpenseRequestEvent] = field(default_factory=list)
    installments: list[ExpenseRequestInstallment] = field(default_factory=list)
    linked: list[Linked] = field(default_factory=list)
    surpluses: "list[State]" = field(default_factory=list)
    quotes: int = 0
    receipts: int = 0

    @property
    def decision(self) -> expense_policy.Expense:
        return decision_of(self.row, self.events)

    @property
    def decided(self) -> expense_policy.ExpenseStatus:
        return expense_policy.status(self.decision, self.circuit, self.limit)

    def last(self, *kinds: str) -> ExpenseRequestEvent | None:
        return next((e for e in reversed(self.events) if e.kind in kinds), None)

    @property
    def commitment_id(self) -> uuid.UUID | None:
        return next((e.commitment_id for e in self.events if e.commitment_id), None)

    @property
    def policy(self) -> policy.Request:
        granted = [s for s in self.surpluses if s.decided is expense_policy.ExpenseStatus.APPROVED]
        until = self.last("approved", "extended")
        justified = self.last("justified")
        return policy.Request(
            decision=self.decided,
            granted_xaf=self.row.amount_xaf + sum((s.row.amount_xaf for s in granted), Decimal(0)),
            funding=policy.Funding(self.row.funding),
            payments=tuple(
                policy.Payment(p.amount_xaf, p.settled, p.files > 0) for p in self.linked
            ),
            until=until.until if until else None,
            closed=self.last("closed") is not None,
            justified_xaf=justified.spent_xaf if justified else None,
            surplus_waiting=any(
                policy.RequestStatus(s.decided.value) in policy.WAITING for s in self.surpluses
            ),
        )

    def pay_by(self, today: date) -> date | None:
        plan = [i.due_on for i in self.installments]
        return policy.pay_by(self.policy, self.row.wanted_on, plan, today)

    @property
    def payers(self) -> frozenset[uuid.UUID]:
        return expense_policy.payers(self.decision, self.circuit)

    @property
    def extenders(self) -> frozenset[uuid.UUID]:
        """Qui a accordé la demande, ou qui l'accorderait aujourd'hui."""
        first = expense_policy.first_validators(self.decision, self.circuit)
        return (first | frozenset(self.decision.approvals)) - self.decision.involved

    def plan(self) -> list[tuple[date, Decimal]]:
        """Quand l'argent accordé doit sortir, surplus accordés compris."""
        own = [(i.due_on, i.amount_xaf) for i in self.installments] or [
            (self.row.wanted_on, self.row.amount_xaf)
        ]
        for surplus in self.surpluses:
            if surplus.decided is expense_policy.ExpenseStatus.APPROVED:
                own += surplus.plan()
        return own


def decision_of(
    row: ExpenseRequest, events: Iterable[ExpenseRequestEvent]
) -> expense_policy.Expense:
    """La demande vue par le circuit des dépenses (§5.3)."""
    events = list(events)
    return expense_policy.Expense(
        author=row.author_id,
        amount_xaf=row.circuit_amount_xaf,
        approvals=tuple(e.actor_id for e in events if e.kind == "approved" and e.actor_id),
        rejected=any(e.kind == "rejected" for e in events),
        cancelled=any(e.kind == "cancelled" for e in events),
        over_budget=row.over_budget,
        excluded=frozenset(p for p in (row.beneficiary_id, row.conflict_id) if p is not None),
    )


def _by_request[T: (ExpenseRequestEvent, ExpenseRequestInstallment, ExpenseRequestFile)](
    rows: Iterable[T],
) -> dict[uuid.UUID, list[T]]:
    found: dict[uuid.UUID, list[T]] = defaultdict(list)
    for row in rows:
        found[row.request_id].append(row)
    return found


def linked_to(db: Session, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, list[Linked]]:
    """Dépenses liées à chaque demande, dans l'ordre."""
    found: dict[uuid.UUID, list[Linked]] = defaultdict(list)
    rows = list(
        db.scalars(
            select(Expense)
            .where(Expense.request_id.in_(ids))
            .order_by(Expense.submitted_at, Expense.id)
        )
    )
    if not rows:
        return found
    keys = [r.id for r in rows]
    payments = {
        p.expense_id: p
        for p in db.scalars(select(ExpensePayment).where(ExpensePayment.expense_id.in_(keys)))
    }
    withdrawn = set(
        db.scalars(
            select(ExpenseEvent.expense_id).where(
                ExpenseEvent.expense_id.in_(keys), ExpenseEvent.kind == "cancelled"
            )
        )
    )
    corrections = corrections_of(db, keys)
    files: dict[uuid.UUID, int] = defaultdict(int)
    for expense_id in db.scalars(
        select(ExpenseFile.expense_id).where(ExpenseFile.expense_id.in_(keys))
    ):
        files[expense_id] += 1
    for row in rows:
        if row.request_id is not None:
            found[row.request_id].append(
                Linked(
                    row,
                    payments.get(row.id),
                    corrected(row.amount_xaf, corrections[row.id]),
                    files[row.id],
                    row.id in withdrawn,
                )
            )
    return found


def states(
    db: Session, rows: list[ExpenseRequest], at: datetime, settings: object
) -> dict[uuid.UUID, State]:
    """L'état de chaque demande, avec ses surplus ; même nombre de requêtes quel que soit le
    nombre de demandes."""
    if not rows:
        return {}
    ids = {r.id for r in rows}
    extra = [
        r
        for r in db.scalars(select(ExpenseRequest).where(ExpenseRequest.surplus_of_id.in_(ids)))
        if r.id not in ids
    ]
    everyone = [*rows, *extra]
    keys = [r.id for r in everyone]
    events = _by_request(
        db.scalars(
            select(ExpenseRequestEvent)
            .where(ExpenseRequestEvent.request_id.in_(keys))
            .order_by(ExpenseRequestEvent.seq)
        )
    )
    installments = _by_request(
        db.scalars(
            select(ExpenseRequestInstallment)
            .where(ExpenseRequestInstallment.request_id.in_(keys))
            .order_by(ExpenseRequestInstallment.position)
        )
    )
    files = _by_request(
        db.scalars(select(ExpenseRequestFile).where(ExpenseRequestFile.request_id.in_(keys)))
    )
    linked = linked_to(db, keys)
    circuits = circuits_for(db, {r.department_id for r in everyone}, at)
    limit = threshold(settings)
    found = {
        r.id: State(
            row=r,
            circuit=circuits[r.department_id],
            limit=limit,
            events=events[r.id],
            installments=installments[r.id],
            linked=linked[r.id],
            quotes=sum(1 for f in files[r.id] if f.kind == "quote"),
            receipts=sum(1 for f in files[r.id] if f.kind == "receipt"),
        )
        for r in everyone
    }
    for state in found.values():
        parent = state.row.surplus_of_id
        if parent in found:
            found[parent].surpluses.append(state)
    return found


def state_of(db: Session, row: ExpenseRequest, at: datetime, settings: object) -> State:
    return states(db, [row], at, settings)[row.id]


def lock(db: Session, request_id: uuid.UUID) -> None:
    """Deux gestes sur la même demande se suivent. Toujours pris avant celui d'une dépense."""
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.expense_request.{request_id}"},
    )


@dataclass(frozen=True)
class Reserved:
    department_id: uuid.UUID
    day: date
    amount_xaf: Decimal


def alive(db: Session) -> list[ExpenseRequest]:
    """Demandes ni refusées, ni annulées, ni clôturées."""
    over = exists().where(
        ExpenseRequestEvent.request_id == ExpenseRequest.id,
        ExpenseRequestEvent.kind.in_(("rejected", "cancelled", "closed")),
    )
    return list(db.scalars(select(ExpenseRequest).where(~over)))


def reserved(db: Session, at: datetime, settings: object) -> tuple[list[Reserved], list[Reserved]]:
    """Ce que les demandes réservent, à ses dates : (accordé et pas encore dépensé, en attente
    d'accord). Un surplus accordé compte avec sa demande."""
    today = local_day(at)
    engaged: list[Reserved] = []
    waiting: list[Reserved] = []
    for state in states(db, alive(db), at, settings).values():
        row = state.row
        if policy.RequestStatus(state.decided.value) in policy.WAITING:
            left, target = row.amount_xaf, waiting
        elif row.surplus_of_id is None:
            left, target = policy.engaged(state.policy, today), engaged
        else:
            continue
        target += [
            Reserved(row.department_id, day, amount)
            for day, amount in policy.spread(state.plan(), left, today)
        ]
    return engaged, waiting


# --- Bénéficiaires extérieurs ---


@dataclass(frozen=True)
class PayeeState:
    row: ExternalPayee
    method: ExternalPayeeMethod | None
    verified: frozenset[uuid.UUID | None]
    archived: bool

    @property
    def rule(self) -> policy.Payee:
        return policy.Payee(
            self.method.id if self.method else None,
            self.method.recorded_by if self.method else self.row.created_by,
            self.verified,
            self.archived,
        )

    @property
    def status(self) -> policy.PayeeStatus:
        return policy.payee_status(self.rule)


def payees(db: Session, ids: Collection[uuid.UUID] | None = None) -> dict[uuid.UUID, PayeeState]:
    query = select(ExternalPayee).order_by(ExternalPayee.name)
    if ids is not None:
        if not ids:
            return {}
        query = query.where(ExternalPayee.id.in_(ids))
    rows = list(db.scalars(query))
    keys = [r.id for r in rows]
    if not keys:
        return {}
    methods = {
        m.payee_id: m
        for m in db.scalars(
            select(ExternalPayeeMethod)
            .where(ExternalPayeeMethod.payee_id.in_(keys))
            .order_by(ExternalPayeeMethod.seq)
        )
    }
    verified: dict[uuid.UUID, set[uuid.UUID | None]] = defaultdict(set)
    archived = set()
    for event in db.scalars(
        select(ExternalPayeeEvent).where(ExternalPayeeEvent.payee_id.in_(keys))
    ):
        if event.kind == "archived":
            archived.add(event.payee_id)
        else:
            verified[event.payee_id].add(event.method_id)
    return {
        r.id: PayeeState(r, methods.get(r.id), frozenset(verified[r.id]), r.id in archived)
        for r in rows
    }


def unverified_payee(db: Session, row: Expense) -> bool:
    """L'entreprise paierait un bénéficiaire extérieur pas encore vérifié (RG-65)."""
    if row.request_id is None or row.paid_by != "company":
        return False
    payee_id = db.scalar(select(ExpenseRequest.payee_id).where(ExpenseRequest.id == row.request_id))
    if payee_id is None:
        return False
    return payees(db, [payee_id])[payee_id].status is not policy.PayeeStatus.VERIFIED


# --- Worker ---


def follow_up(engine: Engine, sender: MailSender, at: datetime, settings: object) -> int:
    """Chaque jour : demandes expirées ou près de l'être, avances pas encore versées la veille.
    Un seul mail par échéance ; aucune donnée dans le mail."""
    today = local_day(at)
    sent = 0
    with Session(engine) as db, db.begin():
        done = {
            (r.request_id, r.kind, r.due_on) for r in db.scalars(select(ExpenseRequestReminder))
        }
        finance = holders(db, at).finance
        for state in states(db, alive(db), at, settings).values():
            row, current = state.row, state.policy
            if row.surplus_of_id is not None:
                continue
            status = policy.status(current, today)
            if status is policy.RequestStatus.EXPIRED:
                if (last := state.last("expired", "extended")) and last.kind == "expired":
                    continue
                event = ExpenseRequestEvent(request_id=row.id, kind="expired", occurred_at=at)
                db.add(event)
                db.flush()
                record_event(
                    db,
                    category=Category.BUSINESS,
                    action="expense_request.expired",
                    actor_id=None,
                    resource_type="expense_request",
                    resource_id=row.id,
                    occurred_at=at,
                    after={"event_id": event.id},
                    chain=CHAIN,
                )
                sent += notify(
                    db,
                    sender,
                    {row.author_id} | state.extenders,
                    NotificationTitle.EXPENSE_REQUEST_EXPIRED,
                    path=PATH,
                )
                continue
            due: list[tuple[str, date, set[uuid.UUID], NotificationTitle]] = []
            if (
                status is policy.RequestStatus.APPROVED
                and current.until is not None
                and (current.until - today).days <= policy.EXPIRY_NOTICE_DAYS
            ):
                due.append(
                    (
                        "expiring",
                        current.until,
                        {row.author_id},
                        NotificationTitle.EXPENSE_REQUEST_EXPIRING,
                    )
                )
            if policy.late_advance(current, row.wanted_on, today):
                due.append(
                    (
                        "advance_late",
                        row.wanted_on,
                        {row.author_id} | finance,
                        NotificationTitle.EXPENSE_ADVANCE_LATE,
                    )
                )
            for kind, day, people, title in due:
                if (row.id, kind, day) in done:
                    continue
                db.add(ExpenseRequestReminder(request_id=row.id, kind=kind, due_on=day, sent_at=at))
                sent += notify(db, sender, people, title, path=PATH)
    return sent


def rights_of(db: Session, session: CurrentSession, at: datetime) -> frozenset[Permission]:
    return effective_permissions(
        roles_of(db, session.user_id, at), session.amr, session.passkey_count
    )


def visible(db: Session, session: CurrentSession, at: datetime) -> Select[ExpenseRequest]:
    """Ses demandes, celles faites pour soi, celles des pôles dont on est responsable, ou tout."""
    query = select(ExpenseRequest)
    if Permission.EXPENSES_READ_ALL in rights_of(db, session, at):
        return query
    me = session.user_id
    headed = [d for d in departments_of(db, me, at) if me in heads_of(db, d, at)]
    return query.where(
        or_(
            ExpenseRequest.author_id == me,
            ExpenseRequest.beneficiary_id == me,
            ExpenseRequest.department_id.in_(headed),
        )
    )


def find_visible(
    db: Session, session: CurrentSession, request_id: uuid.UUID, at: datetime
) -> ExpenseRequest | None:
    return db.scalar(visible(db, session, at).where(ExpenseRequest.id == request_id))
