"""Statut d'un signalement : le dernier changement, sinon « ouvert » (§4.4)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.policies.reports import ReportStatus
from jini.reports.models import ReportChange


def report_status(db: Session, report_id: uuid.UUID) -> ReportStatus:
    """Les transitions ne vont que dans un sens (open → under_review → resolved | rejected) :
    le statut se déduit de l'ensemble des changements, sans dépendre de leur ordre (deux
    changements peuvent porter le même instant)."""
    seen = {
        ReportStatus(status)
        for status in db.scalars(
            select(ReportChange.status).where(ReportChange.report_id == report_id)
        )
    }
    for final in (ReportStatus.RESOLVED, ReportStatus.REJECTED, ReportStatus.UNDER_REVIEW):
        if final in seen:
            return final
    return ReportStatus.OPEN
