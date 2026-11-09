"""Interface d'envoi et ses implémentations (SMTP, journal, mémoire pour les tests)."""

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Protocol

from jini.config import Settings
from jini.mail.message import MessageMail

journal = logging.getLogger(__name__)
DELAI_SMTP_SECONDES = 15


class EnvoiMailError(Exception):
    """L'envoi a échoué ; le détail technique est journalisé, jamais renvoyé au client."""


class EnvoiMail(Protocol):
    def envoyer(self, message: MessageMail) -> None: ...


class SmtpEnvoi:
    """Envoi par un serveur SMTP (Netim en production, Mailpit en local)."""

    def __init__(self, settings: Settings) -> None:
        if settings.smtp_host is None:
            raise ValueError("JINI_SMTP_HOST manquant")
        self._settings = settings
        self._hote = settings.smtp_host

    def envoyer(self, message: MessageMail) -> None:
        s = self._settings
        courrier = EmailMessage()
        courrier["From"] = s.mail_expediteur
        courrier["To"] = ", ".join(message.destinataires)
        courrier["Subject"] = message.sujet
        courrier["Date"] = formatdate(usegmt=True)
        courrier["Message-ID"] = make_msgid(domain=s.mail_expediteur.split("@")[-1])
        courrier.set_content(message.texte)
        try:
            if s.smtp_securite == "ssl":
                contexte = ssl.create_default_context()
                with smtplib.SMTP_SSL(
                    self._hote, s.smtp_port, timeout=DELAI_SMTP_SECONDES, context=contexte
                ) as smtp:
                    self._authentifier_et_envoyer(smtp, courrier)
            else:
                with smtplib.SMTP(self._hote, s.smtp_port, timeout=DELAI_SMTP_SECONDES) as smtp:
                    if s.smtp_securite == "starttls":
                        smtp.starttls(context=ssl.create_default_context())
                    self._authentifier_et_envoyer(smtp, courrier)
        except (smtplib.SMTPException, OSError) as erreur:
            # Ni destinataires ni contenu dans les journaux : seulement le type d'erreur.
            journal.error("Échec d'envoi de mail (%s)", erreur.__class__.__name__)
            raise EnvoiMailError from erreur

    def _authentifier_et_envoyer(self, smtp: smtplib.SMTP, courrier: EmailMessage) -> None:
        s = self._settings
        if s.smtp_utilisateur and s.smtp_mot_de_passe:
            smtp.login(s.smtp_utilisateur, s.smtp_mot_de_passe.get_secret_value())
        smtp.send_message(courrier)


class JournalEnvoi:
    """Sans serveur SMTP (développement) : rien n'est envoyé, l'événement est journalisé."""

    def envoyer(self, message: MessageMail) -> None:
        journal.info(
            "Mail non envoyé (aucun SMTP configuré) : %d destinataire(s)",
            len(message.destinataires),
        )


class MemoireEnvoi:
    """Pour les tests : conserve les messages au lieu de les envoyer."""

    def __init__(self) -> None:
        self.envoyes: list[MessageMail] = []

    def envoyer(self, message: MessageMail) -> None:
        self.envoyes.append(message)


def fabriquer_envoi(settings: Settings) -> EnvoiMail:
    """SMTP si un serveur est configuré ; sinon journal (refusé sur un serveur par Settings)."""
    if settings.smtp_host is None:
        return JournalEnvoi()
    return SmtpEnvoi(settings)
