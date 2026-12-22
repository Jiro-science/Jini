"""Variables autorisées dans un mail : chacune a un format strict, vérifié à la construction.

Aucun texte libre : un modèle de mail ne peut recevoir que ces types. Une valeur mal formée lève
ValueError avant tout envoi (on préfère un mail non envoyé à un mail qui transporte n'importe quoi).
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum


@dataclass(frozen=True)
class Digest:
    """Empreinte SHA-256 : 64 caractères hexadécimaux minuscules."""

    value: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[0-9a-f]{64}", self.value):
            raise ValueError("Empreinte SHA-256 invalide (64 caractères hexadécimaux attendus)")


@dataclass(frozen=True)
class OneTimeCode:
    """Code à usage unique envoyé par mail : exactement 6 chiffres."""

    value: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[0-9]{6}", self.value):
            raise ValueError("Code à usage unique invalide (6 chiffres attendus)")


@dataclass(frozen=True)
class IdentityUserId:
    """Identifiant d'un compte dans Zitadel : des chiffres seulement (ni nom ni adresse)."""

    value: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[0-9]{6,32}", self.value):
            raise ValueError("Identifiant de compte invalide (6 à 32 chiffres attendus)")


@dataclass(frozen=True)
class InvitationCode:
    """Code d'invitation généré par Zitadel : 6 à 12 lettres majuscules ou chiffres."""

    value: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[A-Z0-9]{6,12}", self.value):
            raise ValueError("Code d'invitation invalide")


@dataclass(frozen=True)
class RecoveryCode:
    """Code de Zitadel pour choisir un nouveau mot de passe après une réinitialisation des
    facteurs (ADR-0052) : 6 à 12 lettres majuscules ou chiffres."""

    value: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[A-Z0-9]{6,12}", self.value):
            raise ValueError("Code de récupération invalide")


@dataclass(frozen=True)
class VerificationCode:
    """Code de vérification d'un document signé : 4 groupes de 4 caractères (base32 Crockford)."""

    value: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{4}(-[0-9A-HJKMNP-TV-Z]{4}){3}", self.value):
            raise ValueError("Code de vérification invalide (format XXXX-XXXX-XXXX-XXXX)")


@dataclass(frozen=True)
class JiniPath:
    """Chemin d'une page de Jini (jamais une adresse externe)."""

    value: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"/[A-Za-z0-9/_\-.]*", self.value) or self.value.startswith("//"):
            raise ValueError("Le lien doit être un chemin interne à Jini")


@dataclass(frozen=True)
class UtcTimestamp:
    """Instant en UTC (datetime avec fuseau UTC obligatoire)."""

    value: datetime

    def __post_init__(self) -> None:
        if self.value.tzinfo is None or self.value.utcoffset() != UTC.utcoffset(self.value):
            raise ValueError("Horodatage invalide (datetime en UTC attendu)")

    def text(self) -> str:
        return self.value.strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class SequenceNumber:
    """Numéro d'entrée dans une chaîne : entier positif ou nul."""

    value: int

    def __post_init__(self) -> None:
        if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value < 0:
            raise ValueError("Numéro de séquence invalide (entier positif ou nul attendu)")


@dataclass(frozen=True)
class DurationMinutes:
    """Durée de validité affichée : de 1 à 60 minutes."""

    value: int

    def __post_init__(self) -> None:
        if isinstance(self.value, bool) or not isinstance(self.value, int):
            raise ValueError("Durée invalide (entier attendu)")
        if not 1 <= self.value <= 60:
            raise ValueError("Durée invalide (de 1 à 60 minutes)")


class ChainName(StrEnum):
    """Chaînes d'intégrité ancrées (SPEC §10.4)."""

    AUDIT = "journal d'audit"
    CAPITAL = "registre du capital"
    VALIDATIONS = "validations"
    SIGNATURES = "signatures"


class AttachmentType(StrEnum):
    PDF = "application/pdf"


# Signature de début de fichier attendue pour chaque type (contenu réel, pas l'extension).
_SIGNATURES = {AttachmentType.PDF: b"%PDF-"}
_EXTENSIONS = {AttachmentType.PDF: "pdf"}
MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024


@dataclass(frozen=True)
class Attachment:
    """Fichier joint : type en liste blanche vérifié sur le contenu, taille bornée, nom régénéré.

    Elle sera construite à partir du stockage de fichiers (ticket « Fichiers ») ; le contenu y
    est déjà contrôlé, et il est revérifié ici avant d'être joint.
    """

    name: str
    type: AttachmentType
    content: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.type, AttachmentType):
            raise ValueError("Type de pièce jointe non autorisé")
        if not re.fullmatch(rf"[a-z0-9][a-z0-9-]{{0,59}}\.{_EXTENSIONS[self.type]}", self.name):
            raise ValueError("Nom de pièce jointe invalide (nom régénéré attendu)")
        if not self.content or len(self.content) > MAX_ATTACHMENT_SIZE:
            raise ValueError("Taille de pièce jointe invalide")
        if not self.content.startswith(_SIGNATURES[self.type]):
            raise ValueError("Le contenu ne correspond pas au type déclaré")
