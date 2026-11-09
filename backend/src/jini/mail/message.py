"""Message prêt à envoyer, produit uniquement par un modèle (jini.mail.modeles).

Validé à la construction : adresses, absence d'injection d'en-têtes, pièces jointes vérifiées.
"""

import re
from dataclasses import dataclass

from jini.mail.variables import PieceJointe

# Volontairement simple : une adresse, sans nom affiché ni commentaire.
ADRESSE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
SUJET_MAX = 150
PIECES_JOINTES_MAX = 5


@dataclass(frozen=True)
class MessageMail:
    destinataires: tuple[str, ...]
    sujet: str
    texte: str
    pieces_jointes: tuple[PieceJointe, ...] = ()

    def __post_init__(self) -> None:
        if not self.destinataires:
            raise ValueError("Au moins un destinataire est requis")
        for adresse in self.destinataires:
            if not ADRESSE.fullmatch(adresse):
                raise ValueError("Adresse de destinataire invalide")
        # Un retour à la ligne dans un en-tête permettrait d'injecter d'autres en-têtes.
        if not self.sujet or len(self.sujet) > SUJET_MAX or any(c in self.sujet for c in "\r\n"):
            raise ValueError("Sujet invalide")
        if len(self.pieces_jointes) > PIECES_JOINTES_MAX or not all(
            isinstance(p, PieceJointe) for p in self.pieces_jointes
        ):
            raise ValueError("Pièces jointes invalides")
