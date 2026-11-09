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
from jini.mail.message import MessageMail
from jini.mail.variables import (
    Chaine,
    CheminJini,
    CodeUnique,
    CodeVerification,
    DureeMinutes,
    Empreinte,
    HorodatageUtc,
    NumeroSequence,
    PieceJointe,
)

PIED = "Message automatique de Jini, merci de ne pas y répondre.\n"


class TitreNotification(StrEnum):
    ESSAI = "Message d'essai de Jini"


@dataclass(frozen=True)
class ModeleMail:
    """Base : vérifie à l'exécution que chaque variable a exactement le type déclaré."""

    def __post_init__(self) -> None:
        types = typing.get_type_hints(type(self))
        for champ in fields(self):
            attendu = types[champ.name]
            if not isinstance(getattr(self, champ.name), attendu):
                raise ValueError(f"Variable « {champ.name} » : {attendu.__name__} attendu")

    def rendre(self, settings: Settings, destinataires: tuple[str, ...]) -> MessageMail:
        raise NotImplementedError


def _lien(settings: Settings, chemin: CheminJini) -> str:
    return settings.app_url.rstrip("/") + chemin.valeur


@dataclass(frozen=True)
class NotificationAction(ModeleMail):
    """Prévenir qu'une action attend dans Jini : titre générique et lien, aucune donnée."""

    titre: TitreNotification
    chemin: CheminJini

    def rendre(self, settings: Settings, destinataires: tuple[str, ...]) -> MessageMail:
        texte = (
            f"Bonjour,\n\n{self.titre.value}.\n\n"
            f"Ouvrir dans Jini : {_lien(settings, self.chemin)}\n\n"
            "Ce message ne contient aucune donnée : connectez-vous à Jini pour voir le détail.\n"
            f"{PIED}"
        )
        return MessageMail(destinataires, f"Jini : {self.titre.value}", texte)


@dataclass(frozen=True)
class AncrageIntegrite(ModeleMail):
    """Empreinte de tête d'une chaîne, envoyée aux fondateurs (D4, D13, SPEC §10.4)."""

    chaine: Chaine
    sequence: NumeroSequence
    empreinte: Empreinte
    horodatage: HorodatageUtc

    def rendre(self, settings: Settings, destinataires: tuple[str, ...]) -> MessageMail:
        texte = (
            "Bonjour,\n\n"
            f"Ancrage d'intégrité de Jini, chaîne « {self.chaine.value} » :\n"
            f"  date (UTC)  : {self.horodatage.texte()}\n"
            f"  entrée n°   : {self.sequence.valeur}\n"
            f"  empreinte   : {self.empreinte.valeur}\n\n"
            "Conservez ce message : il permet de vérifier, hors du serveur, que l'historique de\n"
            "Jini n'a pas été modifié.\n"
            f"{PIED}"
        )
        sujet = f"Jini : ancrage d'intégrité ({self.chaine.value}, n° {self.sequence.valeur})"
        return MessageMail(destinataires, sujet, texte)


@dataclass(frozen=True)
class CodeSignatureExterne(ModeleMail):
    """Code à usage unique d'un signataire externe (D8, D15, RG-20)."""

    code: CodeUnique
    validite: DureeMinutes
    chemin: CheminJini

    def rendre(self, settings: Settings, destinataires: tuple[str, ...]) -> MessageMail:
        texte = (
            "Bonjour,\n\n"
            f"Votre code pour signer un document dans Jini : {self.code.valeur}\n"
            f"Il est valable {self.validite.valeur} minutes et ne sert qu'une fois.\n"
            f"Page de signature : {_lien(settings, self.chemin)}\n\n"
            "Ne communiquez ce code à personne. Si vous n'attendiez pas ce message, ignorez-le.\n"
            f"{PIED}"
        )
        return MessageMail(destinataires, "Jini : votre code de signature", texte)


@dataclass(frozen=True)
class CopieDocumentSigne(ModeleMail):
    """Copie du PDF signé et du certificat de preuve, envoyée à chaque signataire (D15)."""

    document: PieceJointe
    certificat: PieceJointe
    verification: CodeVerification
    chemin_verification: CheminJini

    def rendre(self, settings: Settings, destinataires: tuple[str, ...]) -> MessageMail:
        texte = (
            "Bonjour,\n\n"
            "Vous trouverez en pièces jointes le document signé et son certificat de preuve.\n"
            f"Code de vérification : {self.verification.valeur}\n"
            f"Vérifier l'authenticité : {_lien(settings, self.chemin_verification)}\n\n"
            f"{PIED}"
        )
        return MessageMail(
            destinataires,
            "Jini : copie du document signé",
            texte,
            pieces_jointes=(self.document, self.certificat),
        )
