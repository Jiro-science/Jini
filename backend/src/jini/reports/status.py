"""Statut d'un signalement : le dernier changement, sinon « ouvert » (§4.4)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.policies.reports import ReportStatus
from jini.reports.models import ReportChange


def report_status(db: Session, report_id: uuid.UUID) -> ReportStatus:
    last = db.scalar(
        select(ReportChange.status)
        .where(ReportChange.report_id == report_id)
        .order_by(ReportChange.occurred_at.desc(), ReportChange.id.desc())
        .limit(1)
    )
    return ReportStatus(last) if last else ReportStatus.OPEN
