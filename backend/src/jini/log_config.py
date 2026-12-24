"""Journaux structurés (JSON, une ligne par événement), horodatés en UTC (SPEC §10.5).

- Jamais de jeton ni de secret : un filtre masque les jetons Bearer et les JWT qui auraient
  échappé à la vigilance ; le journal d'accès n'enregistre pas les paramètres d'URL.
- Pas de donnée personnelle inutile : ni adresse IP ni corps de requête dans le journal d'accès
  (le journal d'audit métier, lui, trace l'IP quand c'est requis, SPEC §4.3).
- Chaque ligne d'une requête porte son identifiant (request_id), aussi renvoyé au client.
"""

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import TextIO

from jini.http.request import request_id_var

MASK = "[masqué]"
# Chaque motif garde son préfixe (groupe 1) et remplace la valeur secrète.
_TOKEN_PATTERNS = [
    # Jeton porteur : « Bearer <jeton> ».
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"),
    # JWT (en-tête.charge.signature), même sans « Bearer ».
    re.compile(r"()eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"),
    # Identifiants dans une URL : « schéma://utilisateur:password@hôte ».
    re.compile(r"([a-z][a-z0-9+.-]*://)[^\s/@:]+:[^\s/@]+(?=@)", re.IGNORECASE),
    # Paires « clé=valeur » ou « clé: valeur » dont la clé désigne un secret.
    re.compile(
        r"(?i)\b((?:password|passwd|password|secret|token|jeton|api[_-]?key|cle)"
        r"\s*[=:]\s*)[^\s,;&\"']+"
    ),
]
# Rappel de conception : ne jamais mettre de jeton dans le CHEMIN d'une URL (il serait
# journalisé par jini.access) ; le passer dans le corps de la requête ou un en-tête.
# Champs ajoutés par `extra=` et autorisés dans la sortie (liste fermée).
ALLOWED_FIELDS = ("request_id", "method", "path", "status", "duration_ms")


# Une erreur de la base cite la ligne refusée, valeurs comprises (motif, nom, salaire) : on garde
# le code et la contrainte, jamais le détail (H3, audit du 24/12/2026). Une valeur peut contenir
# des retours à la ligne : on masque jusqu'au repère suivant de la trace.
_DATABASE_DETAIL = re.compile(
    r"^([ |]*(?:DETAIL|CONTEXT|LINE \d+):).*?(?=^[ |]*(?:\[SQL: |\(Background on this error|"
    r"The above exception was|During handling of)|\Z)",
    re.MULTILINE | re.DOTALL,
)


def redact(text: str) -> str:
    text = _DATABASE_DETAIL.sub(lambda m: f"{m.group(1)} {MASK}\n", text)
    for pattern in _TOKEN_PATTERNS:
        text = pattern.sub(lambda m: m.group(1) + MASK, text)
    return text


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        instant = datetime.fromtimestamp(record.created, tz=UTC)
        line: dict[str, object] = {
            "timestamp": instant.strftime("%Y-%m-%dT%H:%M:%S.")
            + f"{instant.microsecond // 1000:03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
        }
        for field_name in ALLOWED_FIELDS:
            if hasattr(record, field_name):
                line[field_name] = getattr(record, field_name)
        if "request_id" not in line and (identifier := request_id_var.get()):
            line["request_id"] = identifier
        if record.exc_info:
            line["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(line, ensure_ascii=False)


def configure_logging(stream: TextIO | None = None, level: int = logging.INFO) -> None:
    """Un seul gestionnaire JSON à la racine ; uvicorn y est raccordé, son journal d'accès coupé."""
    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    # Le journal d'accès d'uvicorn inclut les paramètres d'URL : remplacé par jini.access.
    logging.getLogger("uvicorn.access").disabled = True
    # Les clients HTTP journalisent les URL complètes (paramètres compris) au niveau INFO.
    for name in ("httpx", "httpx2", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
