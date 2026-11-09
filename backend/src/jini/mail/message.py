"""Message prêt à envoyer, produit uniquement par un modèle (jini.mail.templates).

Validé à la construction : adresses, absence d'injection d'en-têtes, pièces jointes vérifiées.
"""

import re
from dataclasses import dataclass

from jini.mail.variables import Attachment

# Volontairement simple : une adresse, sans nom affiché ni commentaire.
ADDRESS = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
MAX_SUBJECT = 150
MAX_ATTACHMENTS = 5


@dataclass(frozen=True)
class MailMessage:
    recipients: tuple[str, ...]
    subject: str
    text: str
    attachments: tuple[Attachment, ...] = ()

    def __post_init__(self) -> None:
        if not self.recipients:
            raise ValueError("Au moins un destinataire est requis")
        for address in self.recipients:
            if not ADDRESS.fullmatch(address):
                raise ValueError("Adresse de destinataire invalide")
        # Un retour à la ligne dans un en-tête permettrait d'injecter d'autres en-têtes.
        if (
            not self.subject
            or len(self.subject) > MAX_SUBJECT
            or any(c in self.subject for c in "\r\n")
        ):
            raise ValueError("Sujet invalide")
        if len(self.attachments) > MAX_ATTACHMENTS or not all(
            isinstance(p, Attachment) for p in self.attachments
        ):
            raise ValueError("Pièces jointes invalides")
