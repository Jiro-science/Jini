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

from jini.http.requete import identifiant_requete

MASQUE = "[masqué]"
# Chaque motif garde son préfixe (groupe 1) et remplace la valeur secrète.
_JETONS = [
    # Jeton porteur : « Bearer <jeton> ».
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"),
    # JWT (en-tête.charge.signature), même sans « Bearer ».
    re.compile(r"()eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"),
    # Identifiants dans une URL : « schéma://utilisateur:mot_de_passe@hôte ».
    re.compile(r"([a-z][a-z0-9+.-]*://)[^\s/@:]+:[^\s/@]+(?=@)", re.IGNORECASE),
    # Paires « clé=valeur » ou « clé: valeur » dont la clé désigne un secret.
    re.compile(
        r"(?i)\b((?:password|passwd|mot_de_passe|secret|token|jeton|api[_-]?key|cle)"
        r"\s*[=:]\s*)[^\s,;&\"']+"
    ),
]
# Rappel de conception : ne jamais mettre de jeton dans le CHEMIN d'une URL (il serait
# journalisé par jini.acces) ; le passer dans le corps de la requête ou un en-tête.
# Champs ajoutés par `extra=` et autorisés dans la sortie (liste fermée).
CHAMPS_AUTORISES = ("request_id", "methode", "chemin", "statut", "duree_ms")


def masquer(texte: str) -> str:
    for motif in _JETONS:
        texte = motif.sub(lambda m: m.group(1) + MASQUE, texte)
    return texte


class FormatJson(logging.Formatter):
    def format(self, enregistrement: logging.LogRecord) -> str:
        instant = datetime.fromtimestamp(enregistrement.created, tz=UTC)
        ligne: dict[str, object] = {
            "horodatage": instant.strftime("%Y-%m-%dT%H:%M:%S.")
            + f"{instant.microsecond // 1000:03d}Z",
            "niveau": enregistrement.levelname,
            "logger": enregistrement.name,
            "message": masquer(enregistrement.getMessage()),
        }
        for champ in CHAMPS_AUTORISES:
            if hasattr(enregistrement, champ):
                ligne[champ] = getattr(enregistrement, champ)
        if "request_id" not in ligne and (identifiant := identifiant_requete.get()):
            ligne["request_id"] = identifiant
        if enregistrement.exc_info:
            ligne["exception"] = masquer(self.formatException(enregistrement.exc_info))
        return json.dumps(ligne, ensure_ascii=False)


def configurer_journalisation(flux: TextIO | None = None, niveau: int = logging.INFO) -> None:
    """Un seul gestionnaire JSON à la racine ; uvicorn y est raccordé, son journal d'accès coupé."""
    gestionnaire = logging.StreamHandler(flux or sys.stdout)
    gestionnaire.setFormatter(FormatJson())
    racine = logging.getLogger()
    racine.handlers = [gestionnaire]
    racine.setLevel(niveau)
    for nom in ("uvicorn", "uvicorn.error"):
        journal = logging.getLogger(nom)
        journal.handlers = []
        journal.propagate = True
    # Le journal d'accès d'uvicorn inclut les paramètres d'URL : remplacé par jini.acces.
    logging.getLogger("uvicorn.access").disabled = True
    # Les clients HTTP journalisent les URL complètes (paramètres compris) au niveau INFO.
    for nom in ("httpx", "httpx2", "httpcore"):
        logging.getLogger(nom).setLevel(logging.WARNING)
