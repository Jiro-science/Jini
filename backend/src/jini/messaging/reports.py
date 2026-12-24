"""Message signalé (SPEC §6.L, RG-41) : transmis au Président, ou à un fondateur si le Président
est concerné, avec les seuls messages voisins, figés au moment du signalement.

Menaces : se servir d'un signalement pour lire une conversation (seuls les messages figés sont
rendus, à la seule personne désignée par la règle) ; signaler un message qu'on ne voit pas (404) ;
faire disparaître la preuve (le texte rendu est celui du moment du signalement, même corrigé ou
supprimé depuis, avec les textes remplacés dans les 30 jours d'avant ; il échappe à
l'effacement tant que le signalement est ouvert) ; garder l'accès par un vieux signalement (il
se ferme quand le motif s'efface, un an après la clôture) ; lecture discrète
(chaque lecture est auditée).
"""

import logging
import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy import or_, select, true
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.capital.notify import notify
from jini.http.rate_limit import RateLimit
from jini.identity.sessions import now
from jini.mail import JiniPath, NotificationTitle
from jini.messaging import cards, polls, service
from jini.messaging.access import (
    DB,
    Reader,
    Writer,
    cipher,
    message,
    per_person,
    refused,
    reveal,
    reveal_title,
)
from jini.messaging.models import (
    Attachment,
    Message,
    MessageReport,
    MessageVersion,
    ReportedMessage,
)
from jini.policies import messaging as policy

logger = logging.getLogger("jini.messaging")
router = APIRouter(prefix="/messaging", tags=["messaging"])
report_limit = RateLimit(maximum=20, window_seconds=60)
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]


class ReasonIn(BaseModel):
    reason: Reason


class ReportSent(BaseModel):
    # Faux : personne ne peut traiter ce signalement, il reste en attente.
    handled: bool


class ReportLine(BaseModel):
    id: uuid.UUID
    reported_at: datetime
    closed_at: datetime | None


class ReportList(BaseModel):
    reports: list[ReportLine]


class ReportedFile(BaseModel):
    id: uuid.UUID
    name: str


class ReplacedText(BaseModel):
    """Texte d'avant une correction ; `body` nul s'il est déjà effacé."""

    title: str | None
    body: str | None
    replaced_at: datetime


class ReportedOut(BaseModel):
    author_id: uuid.UUID
    # Textes remplacés dans les 30 jours d'avant le signalement, du plus ancien au plus récent.
    replaced: list[ReplacedText]
    attachments: list[ReportedFile]
    title: str | None
    body: str | None
    card: cards.CardOut | None
    # Choix d'un sondage.
    options: list[str]
    at: datetime
    reported: bool


class ReportOut(BaseModel):
    id: uuid.UUID
    reporter_id: uuid.UUID
    reason: str | None
    reported_at: datetime
    closed_at: datetime | None
    outcome: str | None
    messages: list[ReportedOut]


def _context(request: Request) -> Context:
    return Context(
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


def _audit(
    db: Session, request: Request, action: str, report: uuid.UUID, actor: uuid.UUID, at: datetime
) -> None:
    record_event(
        db,
        category=Category.SECURITY,
        action=action,
        actor_id=actor,
        resource_type="message_report",
        resource_id=report,
        occurred_at=at,
        context=_context(request),
    )


def _mine(
    db: Session, me: uuid.UUID, people: Iterable[policy.Person], *, waiting: bool
) -> list[MessageReport]:
    """Signalements que la règle confie à cette personne, maintenant."""
    known = list(people)
    query = (
        select(MessageReport, Message.author_id)
        .join(Message, Message.id == MessageReport.message_id)
        .where(MessageReport.erased_at.is_(None))
        .order_by(MessageReport.reported_at.desc())
    )
    if waiting:
        query = query.where(MessageReport.closed_at.is_(None))
    return [
        report
        for report, author in db.execute(query)
        if me in policy.report_handlers(known, author=author, reporter=report.reporter_id)
    ]


def concerned(db: Session, me: uuid.UUID, people: Iterable[policy.Person]) -> set[uuid.UUID]:
    """Auteurs des messages transmis et personnes qui signalent, dans ses signalements."""
    mine = _mine(db, me, people, waiting=False)
    if not mine:
        return set()
    authors = db.scalars(
        select(Message.author_id)
        .join(ReportedMessage, ReportedMessage.message_id == Message.id)
        .where(ReportedMessage.report_id.in_([r.id for r in mine]))
    )
    return {r.reporter_id for r in mine} | set(authors)


def waiting_reports(
    db: Session, me: uuid.UUID, people: Iterable[policy.Person]
) -> list[MessageReport]:
    return _mine(db, me, people, waiting=True)


@router.post(
    "/messages/{message_id}/report",
    response_model=ReportSent,
    status_code=201,
    dependencies=[per_person(report_limit)],
)
def report_message(
    request: Request, message_id: uuid.UUID, data: ReasonIn, session: Writer, db: DB
) -> ReportSent:
    at = now(request)
    box = cipher(request)
    me = service.person(db, session.user_id, at)
    # D'abord ses conversations, puis les groupes quittés depuis peu : une personne retirée après
    # une menace peut encore la signaler.
    former = service.former_message(db, me, message_id, at, lock=True)
    if former is not None and service.message_for(db, me, message_id) is None:
        row, passage = former
        first, last = passage.joined_seq or 0, passage.left_seq
    else:
        row, seen = message(db, me, message_id, lock=True)
        first, last = seen.hidden_until, None
    if row.author_id == me.id:
        raise refused(403, "messaging_refused", "Vous ne signalez pas votre propre message.")
    if row.body is None:
        raise refused(409, "message_deleted", "Ce message est effacé.")
    if db.scalar(
        select(MessageReport.id).where(
            MessageReport.message_id == row.id,
            MessageReport.reporter_id == me.id,
            MessageReport.closed_at.is_(None),
        )
    ):
        raise refused(409, "already_reported", "Vous avez déjà signalé ce message.")
    identifier = uuid.uuid4()
    db.add(
        MessageReport(
            id=identifier,
            message_id=row.id,
            reporter_id=me.id,
            reason=box.encrypt(data.reason.encode(), identifier),
            reported_at=at,
        )
    )
    db.flush()
    # Les voisins que la personne qui signale voit elle-même : ni avant son arrivée, ni après son
    # départ, ni supprimés.
    around = select(Message.id).where(
        Message.conversation_id == row.conversation_id,
        Message.seq > first,
        Message.seq <= last if last is not None else true(),
        Message.deleted_at.is_(None),
        # Le même fil, ou la conversation sans ses fils.
        Message.thread_id.is_(None)
        if row.thread_id is None
        else or_(Message.thread_id == row.thread_id, Message.id == row.thread_id),
    )
    kept = {
        row.id,
        *db.scalars(
            around.where(Message.seq < row.seq)
            .order_by(Message.seq.desc())
            .limit(policy.REPORT_NEIGHBOURS)
        ),
        *db.scalars(
            around.where(Message.seq > row.seq)
            .order_by(Message.seq)
            .limit(policy.REPORT_NEIGHBOURS)
        ),
    }
    db.add_all(ReportedMessage(report_id=identifier, message_id=mid) for mid in kept)
    _audit(db, request, "message_report.created", identifier, me.id, at)
    handlers = policy.report_handlers(
        service.everyone(db, at).values(), author=row.author_id, reporter=me.id
    )
    if not handlers:
        logger.warning("Signalement de message bloqué : personne ne peut le traiter")
        return ReportSent(handled=False)
    notify(
        db,
        request.app.state.mail_sender,
        handlers,
        NotificationTitle.MESSAGE_REPORTED,
        path=JiniPath("/messagerie"),
    )
    return ReportSent(handled=True)


@router.get("/reports", response_model=ReportList)
def reports(request: Request, session: Reader, db: DB) -> ReportList:
    found = _mine(db, session.user_id, service.everyone(db, now(request)).values(), waiting=False)
    return ReportList(
        reports=[
            ReportLine(id=r.id, reported_at=r.reported_at, closed_at=r.closed_at) for r in found
        ]
    )


def handles(db: Session, me: uuid.UUID, message_id: uuid.UUID, at: datetime) -> bool:
    """Un signalement confié à cette personne contient ce message : elle en ouvre les fichiers."""
    known = list(service.everyone(db, at).values())
    return any(
        me in policy.report_handlers(known, author=author, reporter=reporter)
        for author, reporter in db.execute(
            select(Message.author_id, MessageReport.reporter_id)
            .join(MessageReport, MessageReport.message_id == Message.id)
            .join(ReportedMessage, ReportedMessage.report_id == MessageReport.id)
            .where(ReportedMessage.message_id == message_id, MessageReport.erased_at.is_(None))
        )
    )


def _assigned(db: Session, me: uuid.UUID, report_id: uuid.UUID, at: datetime) -> MessageReport:
    row = db.get(MessageReport, report_id, with_for_update=True)
    author = (
        db.scalar(select(Message.author_id).where(Message.id == row.message_id)) if row else None
    )
    if (
        row is None
        or row.erased_at is not None
        or author is None
        or me
        not in policy.report_handlers(
            service.everyone(db, at).values(), author=author, reporter=row.reporter_id
        )
    ):
        raise refused(404, "report_not_found", "Signalement introuvable.")
    return row


@router.get("/reports/{report_id}", response_model=ReportOut)
def read_report(request: Request, report_id: uuid.UUID, session: Reader, db: DB) -> ReportOut:
    at = now(request)
    box = cipher(request)
    row = _assigned(db, session.user_id, report_id, at)
    _audit(db, request, "message_report.read", row.id, session.user_id, at)
    rows = db.scalars(
        select(Message)
        .join(ReportedMessage, ReportedMessage.message_id == Message.id)
        .where(ReportedMessage.report_id == row.id)
        .order_by(Message.seq)
    ).all()
    ids = [m.id for m in rows]
    reported_text = service.texts_at(db, ids, row.reported_at)
    # Une correction faite avant le signalement ne cache pas ce qui avait été écrit.
    replaced: dict[uuid.UUID, list[ReplacedText]] = {}
    for version in db.scalars(
        select(MessageVersion)
        .where(
            MessageVersion.message_id.in_(ids),
            MessageVersion.replaced_at < row.reported_at,
            MessageVersion.replaced_at >= row.reported_at - policy.ERASED_AFTER,
        )
        .order_by(MessageVersion.replaced_at)
    ):
        replaced.setdefault(version.message_id, []).append(
            ReplacedText(
                title=reveal_title(box, version.title, version.message_id),
                body=reveal(box, version.body, version.message_id),
                replaced_at=version.replaced_at,
            )
        )
    files: dict[uuid.UUID, list[ReportedFile]] = {}
    for f in db.scalars(
        select(Attachment).where(Attachment.message_id.in_(ids), Attachment.erased_at.is_(None))
    ):
        if f.message_id is not None:
            files.setdefault(f.message_id, []).append(
                ReportedFile(id=f.id, name=reveal(box, f.name, f.id) or "Fichier")
            )
    # Avec les droits de la personne qui traite : un signalement n'ouvre aucune fiche (RG-40).
    refs = {m.id: (m.card_kind, m.card_id) for m in rows if m.card_kind and m.card_id}
    contents = cards.visible(request, db, session, refs.values())
    asked = polls.polls_of(db, box, ids, now(request))
    return ReportOut(
        id=row.id,
        reporter_id=row.reporter_id,
        reason=reveal(box, row.reason, row.id),
        reported_at=row.reported_at,
        closed_at=row.closed_at,
        outcome=reveal(box, row.outcome, row.id),
        # Supprimé depuis par son auteur : toujours lisible ici, jusqu'à la fin du traitement.
        messages=[
            ReportedOut(
                author_id=m.author_id,
                title=reveal_title(box, reported_text.get(m.id, m).title, m.id),
                body=reveal(box, reported_text.get(m.id, m).body, m.id),
                replaced=replaced.get(m.id, []),
                attachments=files.get(m.id, []),
                options=[o.label for o in asked[m.id].options] if m.id in asked else [],
                card=cards.CardOut(content=contents.get(refs[m.id])) if m.id in refs else None,
                at=m.created_at,
                reported=m.id == row.message_id,
            )
            for m in rows
        ],
    )


@router.post("/reports/{report_id}/close", response_model=ReportLine)
def close_report(
    request: Request, report_id: uuid.UUID, data: ReasonIn, session: Writer, db: DB
) -> ReportLine:
    """Fin du traitement, avec la suite donnée."""
    at = now(request)
    row = _assigned(db, session.user_id, report_id, at)
    if row.closed_at is not None:
        raise refused(409, "report_closed", "Ce signalement est déjà traité.")
    row.outcome = cipher(request).encrypt(data.reason.encode(), row.id)
    row.closed_at, row.closed_by = at, session.user_id
    _audit(db, request, "message_report.closed", row.id, session.user_id, at)
    return ReportLine(id=row.id, reported_at=row.reported_at, closed_at=row.closed_at)
