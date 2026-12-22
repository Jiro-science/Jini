"""Chiffrement du contenu des messages (ADR-0053) : AES-256-GCM de `cryptography`.

- Les clés viennent de `JINI_MESSAGE_KEYS` (« 1:secret,2:secret ») : la plus haute version chiffre,
  toutes déchiffrent. Un secret d'au moins 32 caractères est dérivé en clé par HKDF-SHA256.
- Chaque contenu est lié à son identifiant (donnée associée) : un texte recopié sur une autre
  ligne de la base ne se déchiffre pas.
- Forme stockée : version (2 octets), nonce aléatoire (12 octets), texte chiffré et sceau.
Un fichier joint a sa propre clé, elle-même chiffrée ici : l'oublier rend le fichier illisible.
"""

import os
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

NONCE = 12
MIN_SECRET = 32


class UnreadableContentError(RuntimeError):
    """Contenu altéré, déplacé, ou chiffré avec une clé absente."""


def parse_keys(raw: str) -> dict[int, bytes]:
    keys: dict[int, bytes] = {}
    for part in raw.split(","):
        number, separator, secret = part.strip().partition(":")
        if not separator or not number.isdigit() or not 1 <= int(number) <= 0xFFFF:
            raise ValueError("JINI_MESSAGE_KEYS : attendu « 1:secret,2:secret »")
        if len(secret) < MIN_SECRET:
            raise ValueError("JINI_MESSAGE_KEYS : un secret a au moins 32 caractères")
        if int(number) in keys:
            raise ValueError("JINI_MESSAGE_KEYS : version en double")
        keys[int(number)] = HKDF(
            algorithm=hashes.SHA256(), length=32, salt=None, info=b"jini-messages"
        ).derive(secret.encode())
    return keys


def _seal(key: bytes, data: bytes, bound_to: bytes) -> bytes:
    nonce = os.urandom(NONCE)
    return nonce + AESGCM(key).encrypt(nonce, data, bound_to)


def _open(key: bytes, sealed: bytes, bound_to: bytes) -> bytes:
    try:
        return AESGCM(key).decrypt(sealed[:NONCE], sealed[NONCE:], bound_to)
    except (InvalidTag, ValueError) as exc:
        raise UnreadableContentError from exc


class Cipher:
    def __init__(self, raw_keys: str) -> None:
        self._keys = parse_keys(raw_keys)
        self._current = max(self._keys)

    def encrypt(self, data: bytes, bound_to: uuid.UUID) -> bytes:
        sealed = _seal(self._keys[self._current], data, bound_to.bytes)
        return self._current.to_bytes(2) + sealed

    def decrypt(self, stored: bytes, bound_to: uuid.UUID) -> bytes:
        key = self._keys.get(int.from_bytes(stored[:2]))
        if key is None:
            raise UnreadableContentError
        return _open(key, stored[2:], bound_to.bytes)

    def encrypt_file(self, data: bytes, bound_to: uuid.UUID) -> tuple[bytes, bytes]:
        """Contenu chiffré, et sa clé chiffrée (à garder en base)."""
        key = AESGCM.generate_key(bit_length=256)
        return _seal(key, data, bound_to.bytes), self.encrypt(key, bound_to)

    def decrypt_file(self, sealed: bytes, wrapped_key: bytes, bound_to: uuid.UUID) -> bytes:
        return _open(self.decrypt(wrapped_key, bound_to), sealed, bound_to.bytes)
