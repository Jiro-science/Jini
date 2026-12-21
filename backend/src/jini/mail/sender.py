"""Interface d'envoi et ses implémentations (SMTP, journal, mémoire pour les tests).

L'interface ne reçoit qu'un modèle typé (jini.mail.templates) et des destinataires : aucun chemin
du code ne permet d'envoyer un texte composé librement.
"""

import base64
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Protocol

import httpx2 as httpx

from jini.config import Settings
from jini.mail.message import MailMessage
from jini.mail.templates import MailTemplate

logger = logging.getLogger(__name__)
SMTP_TIMEOUT_SECONDS = 15
RESEND_API_URL = "https://api.resend.com/emails"


class MailSendError(Exception):
    """L'envoi a échoué ; le détail technique est journalisé, jamais renvoyé au client."""


class MailSender(Protocol):
    def send(self, recipients: tuple[str, ...], template: MailTemplate) -> None: ...


def _compose(
    settings: Settings, recipients: tuple[str, ...], template: MailTemplate
) -> MailMessage:
    if not isinstance(template, MailTemplate):
        raise TypeError("Seul un modèle de mail (jini.mail.templates) peut être envoyé")
    return template.render(settings, recipients)


class SmtpSender:
    """Envoi par un serveur SMTP (Netim en production, Mailpit en local)."""

    def __init__(self, settings: Settings) -> None:
        if settings.smtp_host is None:
            raise ValueError("JINI_SMTP_HOST manquant")
        self._settings = settings
        self._host = settings.smtp_host

    def send(self, recipients: tuple[str, ...], template: MailTemplate) -> None:
        s = self._settings
        message = _compose(s, recipients, template)
        email_message = EmailMessage()
        email_message["From"] = s.mail_from
        email_message["To"] = ", ".join(message.recipients)
        email_message["Subject"] = message.subject
        email_message["Date"] = formatdate(usegmt=True)
        email_message["Message-ID"] = make_msgid(domain=s.mail_from.split("@")[-1])
        email_message.set_content(message.text)
        for attachment in message.attachments:
            main_type, sub_type = attachment.type.value.split("/")
            email_message.add_attachment(
                attachment.content, maintype=main_type, subtype=sub_type, filename=attachment.name
            )
        try:
            if s.smtp_security == "ssl":
                context = ssl.create_default_context()
                with smtplib.SMTP_SSL(
                    self._host, s.smtp_port, timeout=SMTP_TIMEOUT_SECONDS, context=context
                ) as smtp:
                    self._authenticate_and_send(smtp, email_message)
            else:
                with smtplib.SMTP(self._host, s.smtp_port, timeout=SMTP_TIMEOUT_SECONDS) as smtp:
                    if s.smtp_security == "starttls":
                        smtp.starttls(context=ssl.create_default_context())
                    self._authenticate_and_send(smtp, email_message)
        except (smtplib.SMTPException, OSError) as exc:
            # Ni destinataires ni contenu dans les journaux : seulement le type d'erreur.
            logger.error("Échec d'envoi de mail (%s)", exc.__class__.__name__)
            raise MailSendError from exc

    def _authenticate_and_send(self, smtp: smtplib.SMTP, email_message: EmailMessage) -> None:
        s = self._settings
        if s.smtp_user and s.smtp_password:
            smtp.login(s.smtp_user, s.smtp_password.get_secret_value())
        smtp.send_message(email_message)


class ResendSender:
    """Envoi via l'API HTTPS Resend (compatible avec les hébergeurs bloquant SMTP)."""

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        if settings.resend_api_key is None:
            raise ValueError("JINI_RESEND_API_KEY manquant")
        self._settings = settings
        self._api_key = settings.resend_api_key.get_secret_value()
        self._transport = transport

    def send(self, recipients: tuple[str, ...], template: MailTemplate) -> None:
        message = _compose(self._settings, recipients, template)
        payload: dict[str, object] = {
            "from": self._settings.mail_from,
            "to": list(message.recipients),
            "subject": message.subject,
            "text": message.text,
        }
        if message.attachments:
            payload["attachments"] = [
                {
                    "filename": item.name,
                    "content": base64.b64encode(item.content).decode("ascii"),
                }
                for item in message.attachments
            ]
        try:
            with httpx.Client(
                timeout=SMTP_TIMEOUT_SECONDS,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = client.post(
                    RESEND_API_URL,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json=payload,
                )
                response.raise_for_status()
        except httpx.HTTPError as exc:
            # Ne jamais journaliser la réponse HTTP : elle peut contenir des données sensibles.
            logger.error("Échec d'envoi Resend (%s)", exc.__class__.__name__)
            raise MailSendError from exc


class LogSender:
    """Sans serveur SMTP (développement) : rien n'est envoyé, l'événement est journalisé."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send(self, recipients: tuple[str, ...], template: MailTemplate) -> None:
        _compose(self._settings, recipients, template)  # valide comme un vrai envoi
        logger.info(
            "Mail %s non envoyé (aucun SMTP configuré) : %d destinataire(s)",
            type(template).__name__,
            len(recipients),
        )


class MemorySender:
    """Pour les tests : conserve les messages composés au lieu de les envoyer."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.sent: list[MailMessage] = []

    def send(self, recipients: tuple[str, ...], template: MailTemplate) -> None:
        self.sent.append(_compose(self._settings, recipients, template))


# Domaines réservés (RFC 2606, RFC 6761) : ils n'appartiennent à personne. Les comptes fictifs
# de la démo Render y ont leur adresse ; un mail vers eux n'arriverait nulle part et userait le
# quota du fournisseur. `.localhost` reste envoyé : en local, Mailpit reçoit ces mails.
RESERVED_DOMAINS = ("example.com", "example.net", "example.org")
RESERVED_TLDS = ("example", "invalid", "test")


def is_reserved(address: str) -> bool:
    domain = address.rpartition("@")[2].lower().rstrip(".")
    return domain.rpartition(".")[2] in RESERVED_TLDS or any(
        domain == d or domain.endswith(f".{d}") for d in RESERVED_DOMAINS
    )


class SkipReservedDomains:
    """Retire les adresses des domaines réservés ; sans destinataire restant, rien ne part."""

    def __init__(self, sender: MailSender) -> None:
        self.provider = sender

    def send(self, recipients: tuple[str, ...], template: MailTemplate) -> None:
        kept = tuple(r for r in recipients if not is_reserved(r))
        if len(kept) < len(recipients):
            logger.info(
                "Mail %s : %d destinataire(s) d'un domaine réservé ignoré(s)",
                type(template).__name__,
                len(recipients) - len(kept),
            )
        if kept:
            self.provider.send(kept, template)


def make_sender(settings: Settings) -> MailSender:
    """Choisit le fournisseur explicitement configuré."""
    sender: MailSender
    if settings.mail_provider == "resend":
        sender = ResendSender(settings)
    elif settings.smtp_host is None:
        sender = LogSender(settings)
    else:
        sender = SmtpSender(settings)
    return SkipReservedDomains(sender)
