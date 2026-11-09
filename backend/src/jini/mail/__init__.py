"""Envoi des mails : une seule interface, implémentation choisie par la configuration (D26).

Règle (SPEC §4.10) : un mail ne contient aucune donnée métier ni personnelle, seulement un titre
pris dans une liste fermée et un lien vers l'outil. Voir gabarits.py.
"""

from jini.mail.envoi import (
    EnvoiMail,
    EnvoiMailError,
    JournalEnvoi,
    MemoireEnvoi,
    SmtpEnvoi,
    fabriquer_envoi,
)
from jini.mail.gabarits import TitreNotification, notification
from jini.mail.message import MessageMail

__all__ = [
    "EnvoiMail",
    "EnvoiMailError",
    "JournalEnvoi",
    "MemoireEnvoi",
    "MessageMail",
    "SmtpEnvoi",
    "TitreNotification",
    "fabriquer_envoi",
    "notification",
]
