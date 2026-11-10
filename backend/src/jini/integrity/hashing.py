"""Empreinte d'une entrée chaînée : SHA-256 d'une forme canonique (JSON trié, compact, UTF-8).

La forme canonique ne dépend ni de l'ordre des clés ni de la base : la vérification hors du
serveur (ticket #14) peut la recalculer à partir d'une sauvegarde. Seule la bibliothèque
standard sert (hashlib) : aucune cryptographie maison.
"""

import hashlib
import json
from collections.abc import Mapping
from typing import Any

# Empreinte « précédente » de la première entrée d'une chaîne.
GENESIS = bytes(32)


def canonical(fields: Mapping[str, Any]) -> bytes:
    return json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def entry_hash(fields: Mapping[str, Any]) -> bytes:
    return hashlib.sha256(canonical(fields)).digest()
