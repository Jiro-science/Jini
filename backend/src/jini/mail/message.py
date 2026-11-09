"""Message à envoyer, validé à la construction (adresses, absence d'injection d'en-têtes)."""

import re
from dataclasses import dataclass

# Volontairement simple : une adresse, sans nom affiché ni commentaire.
ADRESSE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
SUJET_MAX = 150


@dataclass(frozen=True)
class MessageMail:
    destinataires: tuple[str, ...]
    sujet: str
    texte: str

    def __post_init__(self) -> None:
        if not self.destinataires:
            raise ValueError("Au moins un destinataire est requis")
        for adresse in self.destinataires:
            if not ADRESSE.fullmatch(adresse):
                raise ValueError("Adresse de destinataire invalide")
        # Un retour à la ligne dans un en-tête permettrait d'injecter d'autres en-têtes.
        if not self.sujet or len(self.sujet) > SUJET_MAX or any(c in self.sujet for c in "\r\n"):
            raise ValueError("Sujet invalide")
