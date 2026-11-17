"""Suivi des signalements sans réponse (SPEC §4.4, ADR-0032), par le worker chaque jour.

- À `reminder_days` : rappel à la personne chargée du signalement et à son auteur.
- À `escalation_days` : remontée au registre des décisions ; alerte au Président et aux
  fondateurs, et tâche « signalement à trancher » pour le Président (« À faire pour moi »).
« Sans réponse » : aucun changement de statut ni message de la personne chargée. Un signalement
sans personne chargée (aucun fondateur éligible) compte comme sans réponse. Un mail par étape.
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import Engine, exists, select
from sqlalchemy.orm import Session

from jini.capital.notify import notify
from jini.capital.service import holders
from jini.mail import MailSender, NotificationTitle
from jini.policies.reports import followup_stage
from jini.reports.models import Report, ReportChange, ReportMessage, ReportReminder


def answered(db: Session, report: Report) -> bool:
    if db.scalar(select(exists().where(ReportChange.report_id == report.id))):
        return True
    if report.handler_id is None:
        return False
    return bool(
        db.scalar(
            select(
                exists().where(
                    ReportMessage.report_id == report.id,
                    ReportMessage.author_id == report.handler_id,
                )
            )
        )
    )


def escalated_ids(db: Session) -> set[uuid.UUID]:
    return set(
        db.scalars(select(ReportReminder.report_id).where(ReportReminder.stage == "escalation"))
    )


def follow_up_reports(
    engine: Engine, sender: MailSender, at: datetime, *, reminder_days: int, escalation_days: int
) -> int:
    sent = 0
    reminder, escalation = timedelta(days=reminder_days), timedelta(days=escalation_days)
    with Session(engine) as db, db.begin():
        done = {
            (report_id, stage)
            for report_id, stage in db.execute(
                select(ReportReminder.report_id, ReportReminder.stage)
            )
        }
        reports = db.scalars(select(Report).where(Report.created_at <= at - reminder)).all()
        role_holders = None
        for report in reports:
            stage = followup_stage(
                report.created_at, answered(db, report), at, reminder, escalation
            )
            if stage is None or (report.id, stage) in done:
                continue
            db.add(ReportReminder(report_id=report.id, stage=stage, sent_at=at))
            if stage == "escalation":
                # Le rappel est couvert par la remontée : son étape se clôt avec elle.
                if (report.id, "reminder") not in done:
                    db.add(ReportReminder(report_id=report.id, stage="reminder", sent_at=at))
                role_holders = role_holders or holders(db, at)
                sent += notify(
                    db,
                    sender,
                    role_holders.presidents | role_holders.founders,
                    NotificationTitle.REPORT_ESCALATED,
                )
            else:
                people = {report.author_id}
                if report.handler_id is not None:
                    people.add(report.handler_id)
                sent += notify(db, sender, people, NotificationTitle.REPORT_REMINDER)
    return sent
