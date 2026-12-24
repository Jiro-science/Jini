"""Signature : suivi quotidien par le worker (SPEC §6.H).

- **Relance** des signataires internes dont c'est le tour, `signature_reminder_days` jours avant
  l'échéance (une fois) ; un externe n'est pas relancé par mail (son lien n'est connu que par
  son empreinte) : l'émetteur est prévenu à sa place.
- **Expiration** : l'émetteur est prévenu une fois.
- **Reprise du scellement** : une demande terminée mais non scellée (certificat absent, autorité
  d'horodatage injoignable) est scellée dès que c'est possible.
Chaque avis n'est envoyé qu'une fois (`signature_reminders`, en ajout seul).
"""

import logging
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from jini.capital.notify import notify
from jini.config import Settings
from jini.mail import MailSender, NotificationTitle
from jini.policies import signatures as policy
from jini.signatures import service
from jini.signatures.models import SignatureReminder, SignatureRequest

logger = logging.getLogger("jini.signatures")


def _already(db: Session, request_id: Any, signer_id: Any, kind: str) -> bool:
    return (
        db.scalar(
            select(SignatureReminder.id).where(
                SignatureReminder.request_id == request_id,
                SignatureReminder.signer_id.is_(None)
                if signer_id is None
                else SignatureReminder.signer_id == signer_id,
                SignatureReminder.kind == kind,
            )
        )
        is not None
    )


def _context(settings: Settings, sender: MailSender) -> Any:
    """Contexte minimal attendu par `service.finalize` hors d'une requête HTTP (worker)."""
    state = SimpleNamespace(settings=settings, mail_sender=sender, file_store=None)
    return SimpleNamespace(app=SimpleNamespace(state=state), client=None, headers={})


def follow_up(
    engine: Engine, settings: Settings, sender: MailSender, at: datetime, reminder_days: int
) -> int:
    done = 0
    with Session(engine) as db, db.begin():
        for row in db.scalars(select(SignatureRequest)):
            state = service.state_of(db, row)
            status = policy.status(state.plan, at)
            if status is policy.RequestStatus.IN_PROGRESS and at >= row.expires_at - timedelta(
                days=reminder_days
            ):
                for signer in state.signers:
                    plan = state.signer_policy(signer.id)
                    if (
                        policy.signer_status(state.plan, plan, at)
                        is not policy.SignerStatus.TO_SIGN
                    ):
                        continue
                    if _already(db, row.id, signer.id, "reminder"):
                        continue
                    target = {signer.user_id} if signer.user_id else {row.created_by}
                    notify(
                        db,
                        sender,
                        target,
                        NotificationTitle.SIGNATURE_REMINDER,
                        path=service.SIGNATURES_PATH,
                    )
                    db.add(
                        SignatureReminder(
                            request_id=row.id, signer_id=signer.id, kind="reminder", sent_at=at
                        )
                    )
                    done += 1
            elif status is policy.RequestStatus.EXPIRED and not _already(
                db, row.id, None, "expired"
            ):
                notify(
                    db,
                    sender,
                    {row.created_by},
                    NotificationTitle.SIGNATURE_EXPIRED,
                    path=service.SIGNATURES_PATH,
                )
                db.add(SignatureReminder(request_id=row.id, kind="expired", sent_at=at))
                done += 1
            elif status is policy.RequestStatus.COMPLETED and not any(
                e.kind == "sealed" for e in state.events
            ):
                if service.finalize(_context(settings, sender), db, state, at):
                    done += 1
                else:
                    logger.error("Scellement toujours impossible : %s", row.id)
    return done
