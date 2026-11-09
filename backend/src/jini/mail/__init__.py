"""Envoi des mails : une seule interface, des modèles typés, aucun texte libre (D26, SPEC §4.10).

Composer un mail = choisir un modèle de jini.mail.modeles et lui passer des variables de
jini.mail.variables, chacune au format strict validé. Envoyer = EnvoiMail.envoyer(destinataires,
modèle). Pour un nouveau type de mail, ajouter un modèle (revu en PR).
"""

from jini.mail.envoi import (
    EnvoiMail,
    EnvoiMailError,
    JournalEnvoi,
    MemoireEnvoi,
    SmtpEnvoi,
    fabriquer_envoi,
)
from jini.mail.message import MessageMail
from jini.mail.modeles import (
    AncrageIntegrite,
    CodeSignatureExterne,
    CopieDocumentSigne,
    ModeleMail,
    NotificationAction,
    TitreNotification,
)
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
    TypePieceJointe,
)

__all__ = [
    "AncrageIntegrite",
    "Chaine",
    "CheminJini",
    "CodeSignatureExterne",
    "CodeUnique",
    "CodeVerification",
    "CopieDocumentSigne",
    "DureeMinutes",
    "Empreinte",
    "EnvoiMail",
    "EnvoiMailError",
    "HorodatageUtc",
    "JournalEnvoi",
    "MemoireEnvoi",
    "MessageMail",
    "ModeleMail",
    "NotificationAction",
    "NumeroSequence",
    "PieceJointe",
    "SmtpEnvoi",
    "TitreNotification",
    "TypePieceJointe",
    "fabriquer_envoi",
]
