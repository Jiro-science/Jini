"""« À faire pour moi » (#22, SPEC §4.8) : les tâches de la personne connectée, calculées à chaque
lecture à partir des circuits (aucune liste à tenir à jour, donc jamais désynchronisée).

Uniquement ses propres tâches (périmètre) : ce qu'elle peut valider, ce à quoi elle peut
s'opposer (avec l'échéance), ses lignes du capital à vérifier, ce qu'il lui reste à libérer, les
documents qu'elle peut signer maintenant, les signalements qu'elle traite,
l'initialisation à examiner, sa passkey à faire relever. Le tableau de bord court donne sa part
du capital.
"""

import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from jini.bootstrap.status import review_pending_for
from jini.capital.holdings import effective_shares, effective_shares_of
from jini.capital.models import CapitalLineVerification, CapitalMovement
from jini.capital.service import (
    as_policy,
    current_status,
    events_of,
    holders,
    positions,
    shareholder_users,
)
from jini.commitments.service import outdated_expenses
from jini.commitments.service import states as commitment_states
from jini.company_settings.service import current as current_settings
from jini.dates import local_day
from jini.db.session import db_session
from jini.expense_requests.models import ExpenseRequest, ExpenseRequestFile
from jini.expense_requests.service import alive as alive_requests
from jini.expense_requests.service import payees
from jini.expense_requests.service import states as request_states
from jini.expenses.models import (
    Expense,
    ExpenseCorrection,
    ExpenseCorrectionDecision,
    ExpenseEvent,
    ExpenseFile,
    ExpensePayment,
)
from jini.expenses.service import as_policy as expense_as_policy
from jini.expenses.service import circuits_for, corrections_of
from jini.expenses.service import events_of as expense_events_of
from jini.expenses.service import threshold as expense_threshold
from jini.identity.permissions import (
    Permission,
    effective_permissions,
    requires,
    roles_of,
    second_passkey_missing,
    session_roles,
)
from jini.identity.sessions import CurrentSession, now
from jini.organisation.models import Department, PersonProfile
from jini.policies import expense_requests as request_policy
from jini.policies.capital import MovementStatus, may_oppose, may_validate, objection_until
from jini.policies.expense_corrections import may_decide as may_decide_correction
from jini.policies.expenses import may_decide as may_decide_expense
from jini.policies.expenses import may_settle as may_settle_expense
from jini.policies.signatures import may_act as may_sign
from jini.reports.followup import escalated_ids
from jini.reports.models import Report
from jini.reports.status import report_status
from jini.signatures.models import SignatureRequest, SignatureSigner
from jini.signatures.service import state_of as signature_state
from jini.statutes.service import objection_terms
from jini.vault.readings import due_at, pending_for

router = APIRouter(tags=["todo"])
DB = Annotated[Session, Depends(db_session, scope="function")]


class ExpenseBrief(BaseModel):
    """De quoi décider sans ouvrir la fiche (ADR-0062) ; le valideur attendu la voit déjà."""

    description: str
    author: str
    department: str
    amount_xaf: Decimal
    files: int


class Task(BaseModel):
    # Code stable (l'interface choisit le libellé) et lien interne.
    kind: str
    path: str
    resource_id: uuid.UUID | None
    due_at: datetime | None
    # Dépense ou demande à valider seulement ; les autres familles s'ouvrent d'abord (RG-22).
    expense: ExpenseBrief | None = None


class Dashboard(BaseModel):
    my_shares: int
    total_shares: int


class TodoOut(BaseModel):
    tasks: list[Task]
    dashboard: Dashboard


@router.get("/todo", response_model=TodoOut)
def todo(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.OWN_ACCOUNT_READ)],
    db: DB,
) -> TodoOut:
    instant = now(request)
    period = objection_terms(db, request.app.state.settings)
    me = session.user_id
    tasks: list[Task] = []
    roles = roles_of(db, me, instant)
    if second_passkey_missing(roles, session.passkey_count):
        tasks.append(Task(kind="second_passkey", path="/account", resource_id=None, due_at=None))
    if review_pending_for(db, me):
        tasks.append(
            Task(kind="bootstrap_review", path="/initialisation", resource_id=None, due_at=None)
        )

    users = shareholder_users(db)
    role_holders = holders(db, instant)
    rows = list(db.scalars(select(CapitalMovement)))
    events = events_of(db, [row.id for row in rows])
    verified = set(
        db.scalars(
            select(CapitalLineVerification.movement_id).where(CapitalLineVerification.user_id == me)
        )
    )
    for row in rows:
        policy = as_policy(row, users, events[row.id])
        status = current_status(row, events[row.id], instant, period)
        if (
            status is MovementStatus.PROPOSED
            and may_validate(me, policy, role_holders, instant, period).allowed
        ):
            tasks.append(
                Task(
                    kind="capital_validate",
                    path="/capital/registre",
                    resource_id=row.id,
                    due_at=None,
                )
            )
        if may_oppose(me, policy, role_holders, instant, period).allowed:
            tasks.append(
                Task(
                    kind="capital_oppose_possible",
                    path="/capital/registre",
                    resource_id=row.id,
                    due_at=objection_until(policy, instant, period),
                )
            )
        if status is MovementStatus.EFFECTIVE and me in policy.parties and row.id not in verified:
            tasks.append(
                Task(
                    kind="capital_verify", path="/capital/registre", resource_id=row.id, due_at=None
                )
            )
    statuses = {row.id: current_status(row, events[row.id], instant, period) for row in rows}
    for shareholder_id, line in positions(rows, statuses).items():
        if users[shareholder_id] == me and line.next_due:
            due = datetime.combine(line.next_due, time(), tzinfo=UTC)
            tasks.append(Task(kind="capital_payment", path="/fiche", resource_id=None, due_at=due))
    tasks += _signature_tasks(db, me, instant)
    for report_id, handler in db.execute(select(Report.id, Report.handler_id)):
        if handler == me and report_status(db, report_id).value in ("open", "under_review"):
            tasks.append(
                Task(
                    kind="report_handle",
                    path="/capital/registre",
                    resource_id=report_id,
                    due_at=None,
                )
            )

    # Signalement porté au registre des décisions (ADR-0032) : le Président tranche.
    if me in role_holders.presidents:
        for report_id in escalated_ids(db):
            if report_status(db, report_id).value in ("open", "under_review"):
                tasks.append(
                    Task(
                        kind="report_escalated",
                        path="/decisions",
                        resource_id=report_id,
                        due_at=None,
                    )
                )
    settings = current_settings(request, db)
    tasks += _expense_tasks(db, me, instant, settings)
    tasks += _request_tasks(db, me, instant, settings)
    # Engagements (§6.D) : « Toujours utile ? » en attente du référent.
    commitments = commitment_states(db)
    for state in commitments:
        if state.commitment.referent_id == me and state.pending_deadline(local_day(instant)):
            tasks.append(
                Task(
                    kind="commitment_renewal",
                    path="/engagements",
                    resource_id=state.commitment.id,
                    due_at=None,
                )
            )

    # Dépenses créées avec un montant remplacé depuis (#213) : la finance les refuse, les annule ou
    # propose une correction si elles sont payées.
    if me in (role_holders.finance or role_holders.presidents):
        tasks += [
            Task(
                kind="commitment_expense_outdated",
                path="/engagements",
                resource_id=commitment_id,
                due_at=None,
            )
            for commitment_id, expenses in outdated_expenses(db, commitments).items()
            if any(not e.correcting for e in expenses)
        ]

    # Coffre-fort (#169) : documents à lire, échéance la plus proche d'abord.
    tasks += [
        Task(kind="vault_reading", path="/coffre-fort", resource_id=doc, due_at=due_at(due))
        for _request, doc, due in pending_for(db, me)
    ]

    # Le capital n'est montré qu'à qui peut le lire (SPEC §3.2) : jamais à un employé.
    rights = effective_permissions(roles, session.amr, session.passkey_count)
    sees_capital = Permission.CAPITAL_READ_OWN in rights
    restricted = session_roles(db, session, instant)
    if (roles.functions or roles.capacities) and not (
        restricted.functions or restricted.capacities
    ):
        # Rôle sensible sans passkey (D25, red team M1) : ses tâches personnelles seulement,
        # jamais celles de ses rôles (capital à valider, dépenses à payer, signalements).
        tasks = [t for t in tasks if t.kind in PERSONAL_TASKS]
    return TodoOut(
        tasks=tasks,
        dashboard=Dashboard(
            my_shares=effective_shares(db, me),
            total_shares=_total_shares(db) if sees_capital else 0,
        ),
    )


# Tâches qui ne viennent d'aucun rôle : seules montrées tant que la passkey manque.
PERSONAL_TASKS = frozenset(
    {
        "second_passkey",
        "bootstrap_review",
        "capital_verify",
        "capital_payment",
        "signature",
        "vault_reading",
        "expense_receipt_missing",
    }
)


def _signature_tasks(db: Session, me: uuid.UUID, at: datetime) -> list[Task]:
    """Documents dont c'est mon tour de signer (chacun son tour si l'ordre compte)."""
    mine = db.execute(
        select(SignatureRequest, SignatureSigner.id)
        .join(SignatureSigner, SignatureSigner.request_id == SignatureRequest.id)
        .where(SignatureSigner.user_id == me, SignatureRequest.expires_at > at)
        .order_by(SignatureRequest.expires_at)
    ).all()
    return [
        Task(kind="signature", path="/signatures", resource_id=row.id, due_at=row.expires_at)
        for row, signer_id in mine
        if may_sign(signature_state(db, row).plan, signer_id, at).allowed
    ]


def _briefs(db: Session, rows: list[Expense]) -> dict[uuid.UUID, ExpenseBrief]:
    if not rows:
        return {}
    names = {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(
                PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name
            ).where(PersonProfile.user_id.in_({r.author_id for r in rows}))
        )
    }
    departments = {d.id: d.name for d in db.scalars(select(Department))}
    files = {
        expense_id: count
        for expense_id, count in db.execute(
            select(ExpenseFile.expense_id, func.count())
            .where(ExpenseFile.expense_id.in_([r.id for r in rows]))
            .group_by(ExpenseFile.expense_id)
        )
    }
    return {
        r.id: ExpenseBrief(
            description=r.description,
            author=names.get(r.author_id, ""),
            department=departments.get(r.department_id, ""),
            amount_xaf=r.amount_xaf,
            files=files.get(r.id, 0),
        )
        for r in rows
    }


def _expense_tasks(db: Session, me: uuid.UUID, at: datetime, settings: object) -> list[Task]:
    """Dépenses (§4.10, ADR-0031) : celles que j'ai à valider ou à payer (finance, §6.C), et
    mes justificatifs manquants."""
    approvals = (
        select(func.count())
        .where(ExpenseEvent.expense_id == Expense.id, ExpenseEvent.kind == "approved")
        .scalar_subquery()
    )
    closed = exists().where(
        ExpenseEvent.expense_id == Expense.id, ExpenseEvent.kind.in_(("rejected", "cancelled"))
    )
    has_file = exists().where(ExpenseFile.expense_id == Expense.id)
    rows = list(db.scalars(select(Expense).where(~closed, approvals < 2)))
    events = expense_events_of(db, [row.id for row in rows])
    limit = expense_threshold(settings)
    settled = exists().where(ExpensePayment.expense_id == Expense.id)
    # Le versement d'une demande est déjà accordé par elle (RG-63).
    granted = or_(approvals >= 1, Expense.request_id.is_not(None))
    to_pay = list(db.scalars(select(Expense).where(~closed, granted, ~settled)))
    circuits = circuits_for(db, {r.department_id for r in [*rows, *to_pay]}, at)
    mine = [
        row
        for row in rows
        if may_decide_expense(
            me, expense_as_policy(row, events[row.id]), circuits[row.department_id], limit
        ).allowed
    ]
    briefs = _briefs(db, mine)
    tasks = [
        Task(
            kind="expense_validate",
            path="/expenses",
            resource_id=row.id,
            due_at=None,
            expense=briefs[row.id],
        )
        for row in mine
    ]
    events = expense_events_of(db, [row.id for row in to_pay])
    for row in to_pay:
        current = expense_as_policy(row, events[row.id])
        if may_settle_expense(me, current, circuits[row.department_id], limit, None).allowed:
            tasks.append(
                Task(kind="expense_pay", path="/expenses", resource_id=row.id, due_at=None)
            )
    # Corrections de dépenses payées, à valider par le Président (ADR-0055).
    waiting = list(
        db.scalars(
            select(Expense).where(
                Expense.id.in_(
                    select(ExpenseCorrection.expense_id).where(
                        ~exists().where(
                            ExpenseCorrectionDecision.correction_id == ExpenseCorrection.id
                        )
                    )
                )
            )
        )
    )
    corrections = corrections_of(db, [row.id for row in waiting])
    presidents = holders(db, at).presidents if waiting else frozenset()
    tasks += [
        Task(kind="expense_correction", path="/expenses", resource_id=row.id, due_at=None)
        for row in waiting
        if any(
            may_decide_correction(me, c.policy, row.author_id, presidents).allowed
            for c in corrections[row.id]
        )
    ]
    # Une avance de frais se justifie depuis sa demande, après l'achat.
    missing = db.scalars(
        select(Expense.id).where(
            Expense.author_id == me, ~closed, ~has_file, Expense.purchase_on.is_(None)
        )
    )
    tasks += [
        Task(kind="expense_receipt_missing", path="/expenses", resource_id=expense_id, due_at=None)
        for expense_id in missing
    ]
    return tasks


def _request_tasks(db: Session, me: uuid.UUID, at: datetime, settings: object) -> list[Task]:
    """Demandes de dépense (ADR-0066) : à valider, avance à verser ou à justifier, solde à
    encaisser, demande à clôturer ou qui expire ; bénéficiaires à vérifier (finance)."""
    today = local_day(at)
    tasks: list[Task] = []
    to_validate: list[ExpenseRequest] = []

    def add(kind: str, resource_id: uuid.UUID, due_on: date | None = None) -> None:
        due_at = datetime.combine(due_on, time(23, 59), tzinfo=UTC) if due_on else None
        tasks.append(Task(kind=kind, path="/expenses", resource_id=resource_id, due_at=due_at))

    for state in request_states(db, alive_requests(db), at, settings).values():
        row = state.row
        if may_decide_expense(me, state.decision, state.circuit, state.limit).allowed:
            to_validate.append(row)
            continue
        if row.surplus_of_id is not None:
            continue
        current = state.policy
        status = request_policy.status(current, today)
        if status not in request_policy.OPEN:
            continue
        concerned = me in (row.author_id, row.beneficiary_id)
        if me in state.payers:
            if (due := state.pay_by(today)) is not None:
                advance = row.funding == "advance"
                add("expense_advance_pay" if advance else "expense_request_pay", row.id, due)
            elif current.to_return_xaf > 0:
                add("expense_advance_return", row.id)
            elif current.missing_xaf > 0:
                add("expense_advance_complete", row.id)
            elif (
                current.used_xaf >= current.granted_xaf or current.justified_xaf is not None
            ) and request_policy.may_close(me, state.payers, current, None, today).allowed:
                add("expense_request_close", row.id)
        bought = current.justified_xaf is None and row.wanted_on <= today
        if concerned and bought and request_policy.may_justify(current, today).allowed:
            add("expense_advance_justify", row.id)
        if (
            row.author_id == me
            and current.until is not None
            and not current.live
            and (current.until - today).days <= request_policy.EXPIRY_NOTICE_DAYS
        ):
            add("expense_request_expiring", row.id, current.until)
    briefs = _request_briefs(db, to_validate)
    tasks = [
        Task(
            kind="expense_request_validate",
            path="/expenses",
            resource_id=row.id,
            due_at=None,
            expense=briefs[row.id],
        )
        for row in to_validate
    ] + tasks
    finance = holders(db, at).finance
    if me in finance:
        tasks += [
            Task(kind="payee_verify", path="/expenses", resource_id=payee_id, due_at=None)
            for payee_id, payee in payees(db).items()
            if request_policy.may_verify(me, payee.rule, finance).allowed
        ]
    return tasks


def _request_briefs(db: Session, rows: list[ExpenseRequest]) -> dict[uuid.UUID, ExpenseBrief]:
    if not rows:
        return {}
    names = {
        uid: f"{given} {family}"
        for uid, given, family in db.execute(
            select(
                PersonProfile.user_id, PersonProfile.given_name, PersonProfile.family_name
            ).where(PersonProfile.user_id.in_({r.author_id for r in rows}))
        )
    }
    departments = {
        d.id: d.name
        for d in db.scalars(
            select(Department).where(Department.id.in_({r.department_id for r in rows}))
        )
    }
    files = {
        request_id: count
        for request_id, count in db.execute(
            select(ExpenseRequestFile.request_id, func.count())
            .where(ExpenseRequestFile.request_id.in_([r.id for r in rows]))
            .group_by(ExpenseRequestFile.request_id)
        )
    }
    return {
        r.id: ExpenseBrief(
            description=r.description,
            author=names.get(r.author_id, ""),
            department=departments.get(r.department_id, ""),
            amount_xaf=r.amount_xaf,
            files=files.get(r.id, 0),
        )
        for r in rows
    }


def _total_shares(db: Session) -> int:
    """Actions effectives de tous les associés (répartition, RG-06)."""
    held = effective_shares_of(db, set(shareholder_users(db).values()))
    return sum(max(shares, 0) for shares in held.values())
