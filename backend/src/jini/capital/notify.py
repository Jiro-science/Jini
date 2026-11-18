"""Notifications du capital par mail (SPEC §4.10, #22) : modèle typé, titre générique et lien
vers « À faire pour moi », aucune donnée. Un échec d'envoi est journalisé, jamais bloquant : la
tâche reste visible dans l'outil."""

import logging
import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from jini.identity.models import User
from jini.mail import JiniPath, MailSender, MailSendError, NotificationAction, NotificationTitle
from jini.organisation.models import PersonProfile

logger = logging.getLogger("jini.capital")
TODO = JiniPath("/")


def notify(
    db: Session,
    sender: MailSender,
    users: Iterable[uuid.UUID],
    title: NotificationTitle,
    *,
    path: JiniPath = TODO,
) -> int:
    ids = set(users)
    if not ids:
        return 0
    emails = [
        email
        for email in db.scalars(
            select(PersonProfile.email)
            .join(User, User.id == PersonProfile.user_id)
            .where(PersonProfile.user_id.in_(ids), User.status == "active")
        )
        if email
    ]
    sent = 0
    for email in emails:
        try:
            sender.send((email,), NotificationAction(title, path))
            sent += 1
        except MailSendError:
            logger.warning("Notification non envoyée à un destinataire")
    return sent
