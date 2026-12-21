"""Envoi des mails : une seule interface, des modèles typés, aucun texte libre (D26, SPEC §4.10).

Composer un mail = choisir un modèle de jini.mail.templates et lui passer des variables de
jini.mail.variables, chacune au format strict validé. Envoyer = MailSender.envoyer(destinataires,
modèle). Pour un nouveau type de mail, ajouter un modèle (revu en PR).
"""

from jini.mail.message import MailMessage
from jini.mail.sender import (
    LogSender,
    MailSender,
    MailSendError,
    MemorySender,
    ResendSender,
    SmtpSender,
    make_sender,
)
from jini.mail.templates import (
    AccountInvitation,
    ExternalSignatureCode,
    IntegrityAnchor,
    MailTemplate,
    NotificationAction,
    NotificationTitle,
    SignedDocumentCopy,
)
from jini.mail.variables import (
    Attachment,
    AttachmentType,
    ChainName,
    Digest,
    DurationMinutes,
    IdentityUserId,
    InvitationCode,
    JiniPath,
    OneTimeCode,
    SequenceNumber,
    UtcTimestamp,
    VerificationCode,
)

__all__ = [
    "AccountInvitation",
    "Attachment",
    "AttachmentType",
    "ChainName",
    "Digest",
    "DurationMinutes",
    "ExternalSignatureCode",
    "IdentityUserId",
    "IntegrityAnchor",
    "InvitationCode",
    "JiniPath",
    "LogSender",
    "MailMessage",
    "MailSendError",
    "MailSender",
    "MailTemplate",
    "MemorySender",
    "ResendSender",
    "NotificationAction",
    "NotificationTitle",
    "OneTimeCode",
    "SequenceNumber",
    "SignedDocumentCopy",
    "SmtpSender",
    "UtcTimestamp",
    "VerificationCode",
    "make_sender",
]
