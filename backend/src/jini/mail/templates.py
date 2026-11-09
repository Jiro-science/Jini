"""Modèles de mail typés : la seule façon de composer un mail dans Jini.

Chaque modèle déclare ses variables avec un type de jini.mail.variables (format strict, validé)
ou une liste fermée (StrEnum). Aucun paramètre ne reçoit de texte libre : on ne peut pas glisser
par erreur un montant, un nom ou un salaire dans un mail (SPEC §4.10).

Ajouter un mail = ajouter un modèle ici (revu en PR), jamais construire un texte ailleurs.
"""

import typing
from dataclasses import dataclass, fields
from enum import StrEnum

from jini.config import Settings
from jini.mail.message import MailMessage
from jini.mail.variables import (
    Attachment,
    ChainName,
    Digest,
    DurationMinutes,
    JiniPath,
    OneTimeCode,
    SequenceNumber,
    UtcTimestamp,
    VerificationCode,
)

FOOTER = "Message automatique de Jini, merci de ne pas y répondre.\n"


class NotificationTitle(StrEnum):
    TEST = "Message d'essai de Jini"


@dataclass(frozen=True)
class MailTemplate:
    """Base : vérifie à l'exécution que chaque variable a exactement le type déclaré."""

    def __post_init__(self) -> None:
        types = typing.get_type_hints(type(self))
        for field_name in fields(self):
            expected = types[field_name.name]
            if not isinstance(getattr(self, field_name.name), expected):
                raise ValueError(f"Variable « {field_name.name} » : {expected.__name__} attendu")

    def render(self, settings: Settings, recipients: tuple[str, ...]) -> MailMessage:
        raise NotImplementedError


def _link(settings: Settings, path: JiniPath) -> str:
    return settings.app_url.rstrip("/") + path.value


@dataclass(frozen=True)
class NotificationAction(MailTemplate):
    """Prévenir qu'une action attend dans Jini : titre générique et lien, aucune donnée."""

    title: NotificationTitle
    path: JiniPath

    def render(self, settings: Settings, recipients: tuple[str, ...]) -> MailMessage:
        text = (
            f"Bonjour,\n\n{self.title.value}.\n\n"
            f"Ouvrir dans Jini : {_link(settings, self.path)}\n\n"
            "Ce message ne contient aucune donnée : connectez-vous à Jini pour voir le détail.\n"
            f"{FOOTER}"
        )
        return MailMessage(recipients, f"Jini : {self.title.value}", text)


@dataclass(frozen=True)
class IntegrityAnchor(MailTemplate):
    """Empreinte de tête d'une chaîne, envoyée aux fondateurs (D4, D13, SPEC §10.4)."""

    chain: ChainName
    sequence: SequenceNumber
    digest: Digest
    timestamp: UtcTimestamp

    def render(self, settings: Settings, recipients: tuple[str, ...]) -> MailMessage:
        text = (
            "Bonjour,\n\n"
            f"Ancrage d'intégrité de Jini, chaîne « {self.chain.value} » :\n"
            f"  date (UTC)  : {self.timestamp.text()}\n"
            f"  entrée n°   : {self.sequence.value}\n"
            f"  empreinte   : {self.digest.value}\n\n"
            "Conservez ce message : il permet de vérifier, hors du serveur, que l'historique de\n"
            "Jini n'a pas été modifié.\n"
            f"{FOOTER}"
        )
        subject = f"Jini : ancrage d'intégrité ({self.chain.value}, n° {self.sequence.value})"
        return MailMessage(recipients, subject, text)


@dataclass(frozen=True)
class ExternalSignatureCode(MailTemplate):
    """Code à usage unique d'un signataire externe (D8, D15, RG-20)."""

    code: OneTimeCode
    validity: DurationMinutes
    path: JiniPath

    def render(self, settings: Settings, recipients: tuple[str, ...]) -> MailMessage:
        text = (
            "Bonjour,\n\n"
            f"Votre code pour signer un document dans Jini : {self.code.value}\n"
            f"Il est valable {self.validity.value} minutes et ne sert qu'une fois.\n"
            f"Page de signature : {_link(settings, self.path)}\n\n"
            "Ne communiquez ce code à personne. Si vous n'attendiez pas ce message, ignorez-le.\n"
            f"{FOOTER}"
        )
        return MailMessage(recipients, "Jini : votre code de signature", text)


@dataclass(frozen=True)
class SignedDocumentCopy(MailTemplate):
    """Copie du PDF signé et du certificat de preuve, envoyée à chaque signataire (D15)."""

    document: Attachment
    certificate: Attachment
    verification: VerificationCode
    verification_path: JiniPath

    def render(self, settings: Settings, recipients: tuple[str, ...]) -> MailMessage:
        text = (
            "Bonjour,\n\n"
            "Vous trouverez en pièces jointes le document signé et son certificat de preuve.\n"
            f"Code de vérification : {self.verification.value}\n"
            f"Vérifier l'authenticité : {_link(settings, self.verification_path)}\n\n"
            f"{FOOTER}"
        )
        return MailMessage(
            recipients,
            "Jini : copie du document signé",
            text,
            attachments=(self.document, self.certificate),
        )
