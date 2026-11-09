"""Gabarits de mail : titre pris dans une liste fermée et lien vers l'outil, rien d'autre.

Aucun texte libre n'entre dans un mail : on ne peut donc pas y glisser par erreur un montant, un
nom ou un salaire. Pour une nouvelle notification, ajouter un titre générique ci-dessous
(« Une dépense attend votre validation »), jamais une donnée.
"""

from enum import StrEnum

from jini.config import Settings
from jini.mail.message import MessageMail


class TitreNotification(StrEnum):
    ESSAI = "Message d'essai de Jini"


PIED = (
    "Ce message ne contient aucune donnée : connectez-vous à Jini pour voir le détail.\n"
    "Message automatique, merci de ne pas y répondre.\n"
)


def notification(
    settings: Settings, destinataires: tuple[str, ...], titre: TitreNotification, chemin: str
) -> MessageMail:
    """Construit un mail de notification pointant vers une page de Jini."""
    if not chemin.startswith("/") or chemin.startswith("//") or any(c in chemin for c in "\r\n "):
        raise ValueError("Le lien doit être un chemin interne à Jini")
    lien = settings.app_url.rstrip("/") + chemin
    texte = f"Bonjour,\n\n{titre.value}.\n\nOuvrir dans Jini : {lien}\n\n{PIED}"
    return MessageMail(destinataires=destinataires, sujet=f"Jini : {titre.value}", texte=texte)
