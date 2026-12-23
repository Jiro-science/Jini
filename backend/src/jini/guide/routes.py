"""Mode d'emploi : routes (SPEC §4.9, §11.2, #23).

- `GET /api/guide` : les sections du guide permises à la personne (sans doublon pour les rôles
  cumulés), les étapes de sa visite guidée et la notice d'information, avec `acknowledged` :
  la personne a-t-elle lu la version en vigueur ?
- `POST /api/guide/notice` : « J'ai lu » ; une ligne en ajout seul par version, auditée.
Toute session valide y a accès (permission de base) : le guide ne montre que ses propres droits.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.company_settings.service import current
from jini.db.session import db_session
from jini.guide import content
from jini.guide.models import NoticeAcknowledgement
from jini.identity.permissions import Permission, effective_permissions, requires, roles_of
from jini.identity.sessions import CurrentSession, now
from jini.payroll.status import employed

router = APIRouter(tags=["guide"])
DB = Annotated[Session, Depends(db_session, scope="function")]


class SectionOut(BaseModel):
    id: str
    title: str
    path: str
    body: list[str]
    theme: str
    summary: str
    tips: list[str]


class ThemeOut(BaseModel):
    id: str
    title: str


class TourStep(BaseModel):
    id: str
    title: str
    path: str
    text: str


class NoticePart(BaseModel):
    title: str
    text: str


class NoticeOut(BaseModel):
    version: str
    provisional: bool
    # L'essentiel, puis le texte complet.
    summary: list[NoticePart]
    parts: list[NoticePart]
    acknowledged: bool


class GuideOut(BaseModel):
    themes: list[ThemeOut]
    sections: list[SectionOut]
    tour: list[TourStep]
    notice: NoticeOut


class NoticeAcknowledged(BaseModel):
    version: str


def _acknowledged(db: Session, session: CurrentSession) -> bool:
    return (
        db.scalar(
            select(NoticeAcknowledgement.id).where(
                NoticeAcknowledgement.user_id == session.user_id,
                NoticeAcknowledgement.version == content.NOTICE_VERSION,
            )
        )
        is not None
    )


@router.get("/guide", response_model=GuideOut)
def guide(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.OWN_ACCOUNT_READ)],
    db: DB,
) -> GuideOut:
    roles = roles_of(db, session.user_id, now(request))
    granted = {str(p) for p in effective_permissions(roles, session.amr, session.passkey_count)}
    # Pas de fiches de paie pour un associé qui n'est pas salarié.
    if not employed(db, session.user_id, roles):
        granted.discard(str(Permission.PAYSLIPS_READ_OWN))
    contact = current(request, db).privacy_contact_email
    return GuideOut(
        themes=[ThemeOut(id=i, title=t) for i, t in content.THEMES],
        sections=[
            SectionOut(
                id=s.id,
                title=s.title,
                path=s.path,
                theme=s.theme,
                summary=s.summary,
                body=list(s.body),
                tips=list(s.tips),
            )
            for s in content.sections_for(granted)
        ],
        tour=[
            TourStep(id=s.id, title=s.title, path=s.path, text=s.tour or "")
            for s in content.tour_for(granted)
        ],
        notice=NoticeOut(
            version=content.NOTICE_VERSION,
            provisional=content.NOTICE_PROVISIONAL,
            summary=[NoticePart(title=t, text=x) for t, x in content.notice_summary(contact)],
            parts=[NoticePart(title=t, text=x) for t, x in content.notice(contact)],
            acknowledged=_acknowledged(db, session),
        ),
    )


@router.post("/guide/notice", response_model=NoticeAcknowledged)
def acknowledge_notice(
    request: Request,
    session: Annotated[CurrentSession, requires(Permission.OWN_ACCOUNT_READ, csrf=True)],
    db: DB,
) -> NoticeAcknowledged:
    instant = now(request)
    # Idempotent : un second « J'ai lu » ne crée ni ligne ni entrée d'audit.
    row_id = db.scalar(
        insert(NoticeAcknowledgement)
        .values(user_id=session.user_id, version=content.NOTICE_VERSION, acknowledged_at=instant)
        .on_conflict_do_nothing(index_elements=["user_id", "version"])
        .returning(NoticeAcknowledgement.id)
    )
    if row_id is not None:
        record_event(
            db,
            category=Category.BUSINESS,
            action="notice.acknowledged",
            actor_id=session.user_id,
            resource_type="notice",
            resource_id=row_id,
            occurred_at=instant,
            after={"version": content.NOTICE_VERSION},
            context=Context(
                ip_address=request.client.host if request.client else None,
                user_agent=request.headers.get("user-agent"),
            ),
        )
    return NoticeAcknowledged(version=content.NOTICE_VERSION)
