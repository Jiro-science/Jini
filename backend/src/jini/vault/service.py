"""Coffre-fort : alertes d'échéance (SPEC §6.F), lancées chaque jour par le worker.

Pour chaque document en vigueur (non remplacé) qui arrive à échéance dans le délai d'alerte,
puis qui est échu, la finance et le Président reçoivent un avis (lien seulement, aucune donnée),
une seule fois par document et par type.
"""

from datetime import datetime

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, aliased

from jini.capital.notify import notify
from jini.capital.service import holders
from jini.dates import local_day
from jini.mail import JiniPath, MailSender, NotificationTitle
from jini.policies.vault import expiry_status
from jini.vault.models import VaultDocument, VaultExpiryNotice

VAULT_PATH = JiniPath("/coffre-fort")


def current_documents(db: Session) -> list[VaultDocument]:
    """Les documents qu'aucune nouvelle version ne remplace."""
    newer = aliased(VaultDocument)
    return list(
        db.scalars(
            select(VaultDocument).where(
                ~select(newer.id).where(newer.replaces_id == VaultDocument.id).exists()
            )
        )
    )


def alert_expiries(engine: Engine, sender: MailSender, at: datetime, alert_days: int) -> int:
    today = local_day(at)
    sent = 0
    with Session(engine) as db, db.begin():
        done = {(n.document_id, n.kind) for n in db.scalars(select(VaultExpiryNotice))}
        due = []
        for document in current_documents(db):
            status = expiry_status(document.expires_on, today, alert_days)
            if status in ("expiring", "expired") and (document.id, status) not in done:
                db.add(VaultExpiryNotice(document_id=document.id, kind=status, sent_at=at))
                due.append(status)
        if due:
            db.flush()
            people = holders(db, at)
            title = (
                NotificationTitle.VAULT_EXPIRED
                if "expired" in due
                else NotificationTitle.VAULT_EXPIRING
            )
            sent = notify(db, sender, people.presidents | people.finance, title, path=VAULT_PATH)
    return sent
