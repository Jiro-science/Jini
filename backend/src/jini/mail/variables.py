"""Variables autorisées dans un mail : chacune a un format strict, vérifié à la construction.

Aucun texte libre : un modèle de mail ne peut recevoir que ces types. Une valeur mal formée lève
ValueError avant tout envoi (on préfère un mail non envoyé à un mail qui transporte n'importe quoi).
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum


@dataclass(frozen=True)
class Empreinte:
    """Empreinte SHA-256 : 64 caractères hexadécimaux minuscules."""

    valeur: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[0-9a-f]{64}", self.valeur):
            raise ValueError("Empreinte SHA-256 invalide (64 caractères hexadécimaux attendus)")


@dataclass(frozen=True)
class CodeUnique:
    """Code à usage unique envoyé par mail : exactement 6 chiffres."""

    valeur: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[0-9]{6}", self.valeur):
            raise ValueError("Code à usage unique invalide (6 chiffres attendus)")


@dataclass(frozen=True)
class CodeVerification:
    """Code de vérification d'un document signé : 4 groupes de 4 caractères (base32 Crockford)."""

    valeur: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{4}(-[0-9A-HJKMNP-TV-Z]{4}){3}", self.valeur):
            raise ValueError("Code de vérification invalide (format XXXX-XXXX-XXXX-XXXX)")


@dataclass(frozen=True)
class CheminJini:
    """Chemin d'une page de Jini (jamais une adresse externe)."""

    valeur: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"/[A-Za-z0-9/_\-.]*", self.valeur) or self.valeur.startswith("//"):
            raise ValueError("Le lien doit être un chemin interne à Jini")


@dataclass(frozen=True)
class HorodatageUtc:
    """Instant en UTC (datetime avec fuseau UTC obligatoire)."""

    valeur: datetime

    def __post_init__(self) -> None:
        if self.valeur.tzinfo is None or self.valeur.utcoffset() != UTC.utcoffset(self.valeur):
            raise ValueError("Horodatage invalide (datetime en UTC attendu)")

    def texte(self) -> str:
        return self.valeur.strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class NumeroSequence:
    """Numéro d'entrée dans une chaîne : entier positif ou nul."""

    valeur: int

    def __post_init__(self) -> None:
        if isinstance(self.valeur, bool) or not isinstance(self.valeur, int) or self.valeur < 0:
            raise ValueError("Numéro de séquence invalide (entier positif ou nul attendu)")


@dataclass(frozen=True)
class DureeMinutes:
    """Durée de validité affichée : de 1 à 60 minutes."""

    valeur: int

    def __post_init__(self) -> None:
        if isinstance(self.valeur, bool) or not isinstance(self.valeur, int):
            raise ValueError("Durée invalide (entier attendu)")
        if not 1 <= self.valeur <= 60:
            raise ValueError("Durée invalide (de 1 à 60 minutes)")


class Chaine(StrEnum):
    """Chaînes d'intégrité ancrées (SPEC §10.4)."""

    AUDIT = "journal d'audit"
    CAPITAL = "registre du capital"
    VALIDATIONS = "validations"
    SIGNATURES = "signatures"


class TypePieceJointe(StrEnum):
    PDF = "application/pdf"


# Signature de début de fichier attendue pour chaque type (contenu réel, pas l'extension).
_SIGNATURES = {TypePieceJointe.PDF: b"%PDF-"}
_EXTENSIONS = {TypePieceJointe.PDF: "pdf"}
TAILLE_MAX_PIECE_JOINTE = 10 * 1024 * 1024


@dataclass(frozen=True)
class PieceJointe:
    """Fichier joint : type en liste blanche vérifié sur le contenu, taille bornée, nom régénéré.

    Elle sera construite à partir du stockage de fichiers (ticket « Fichiers ») ; le contenu y
    est déjà contrôlé, et il est revérifié ici avant d'être joint.
    """

    nom: str
    type: TypePieceJointe
    contenu: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.type, TypePieceJointe):
            raise ValueError("Type de pièce jointe non autorisé")
        if not re.fullmatch(rf"[a-z0-9][a-z0-9-]{{0,59}}\.{_EXTENSIONS[self.type]}", self.nom):
            raise ValueError("Nom de pièce jointe invalide (nom régénéré attendu)")
        if not self.contenu or len(self.contenu) > TAILLE_MAX_PIECE_JOINTE:
            raise ValueError("Taille de pièce jointe invalide")
        if not self.contenu.startswith(_SIGNATURES[self.type]):
            raise ValueError("Le contenu ne correspond pas au type déclaré")
