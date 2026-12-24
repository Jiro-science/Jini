"""Vérification de Jini HORS DU SERVEUR, sur le poste d'un fondateur (D13, SPEC §10.4, ADR-0025).

Ce fichier se suffit à lui-même : Python 3.11 ou plus, bibliothèque standard seulement. Il ne
dépend pas du reste de Jini, pour qu'on puisse le lire en entier avant de lui faire confiance.

Entrées :
- l'export des chaînes (`python -m jini.integrity.export`, fait sur une sauvegarde restaurée) :
  une ligne JSON par entrée, {"fields": {...}, "hash": "<hex>"} ;
- les empreintes à comparer : celles reçues par mail (`--anchor audit:42:<empreinte>`) et/ou les
  ancrages téléchargés du bucket (`--anchors-dir <dossier>`, fichiers .json).

Contrôles : numéros consécutifs depuis 1, chaque entrée liée à la précédente, empreinte de chaque
entrée recalculée (SHA-256 de sa forme canonique), puis chaque empreinte ancrée retrouvée à
l'identique au même numéro. Code de sortie 0 si tout concorde, 1 sinon.

Usage : python offline.py export.jsonl --anchor audit:42:9f… [--anchors-dir ancrages/]
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

GENESIS = "00" * 32


def canonical(fields: dict[str, Any]) -> bytes:
    """Même forme canonique que Jini : JSON trié, compact, UTF-8."""
    return json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def check_chains(lines: list[str]) -> tuple[dict[str, dict[int, str]], list[str]]:
    """Recalcule chaque chaîne de l'export. Renvoie les empreintes par chaîne et numéro."""
    hashes: dict[str, dict[int, str]] = {}
    problems: list[str] = []
    previous: dict[str, str] = {}
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
            fields, digest = entry["fields"], entry["hash"]
            chain, sequence = str(fields["chain"]), int(fields["sequence"])
        except (ValueError, KeyError, TypeError):
            problems.append(f"ligne {number} illisible")
            continue
        expected_sequence = len(hashes.setdefault(chain, {})) + 1
        if sequence != expected_sequence:
            problems.append(f"chaîne {chain} : n°{sequence} au lieu de n°{expected_sequence}")
        if fields.get("previous_hash") != previous.get(chain, GENESIS):
            problems.append(f"chaîne {chain} : n°{sequence} non liée à l'entrée précédente")
        if hashlib.sha256(canonical(fields)).hexdigest() != digest:
            problems.append(f"chaîne {chain} : n°{sequence} modifiée (empreinte recalculée)")
        hashes[chain][sequence] = digest
        previous[chain] = digest
    return hashes, problems


def read_anchors(values: list[str], directory: Path | None) -> list[tuple[str, int, str, str]]:
    """(chaîne, numéro, empreinte, origine) depuis les options et les fichiers du dossier."""
    anchors = []
    for value in values:
        chain, sequence, digest = value.split(":")
        anchors.append((chain, int(sequence), digest.lower(), "option"))
    if directory is not None:
        for path in sorted(directory.rglob("*.json")):
            for item in json.loads(path.read_text(encoding="utf-8"))["chains"]:
                anchors.append((item["chain"], int(item["sequence"]), item["hash"], path.name))
    return anchors


def compare(
    hashes: dict[str, dict[int, str]], anchors: list[tuple[str, int, str, str]]
) -> list[str]:
    problems = []
    for chain, sequence, digest, origin in anchors:
        if sequence == 0:
            continue
        found = hashes.get(chain, {}).get(sequence)
        if found is None:
            problems.append(f"{origin} : chaîne {chain}, entrée ancrée n°{sequence} absente")
        elif found != digest:
            problems.append(f"{origin} : chaîne {chain}, n°{sequence} différente de l'ancrage")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Vérifier les chaînes de Jini hors du serveur.")
    parser.add_argument("export", type=Path, help="export JSONL des chaînes")
    parser.add_argument("--anchor", action="append", default=[], help="chaîne:numéro:empreinte")
    parser.add_argument("--anchors-dir", type=Path, help="dossier d'ancrages téléchargés")
    args = parser.parse_args(argv)

    hashes, problems = check_chains(args.export.read_text(encoding="utf-8").splitlines())
    anchors = read_anchors(args.anchor, args.anchors_dir)
    problems += compare(hashes, anchors)
    for chain, entries in sorted(hashes.items()):
        print(f"Chaîne {chain} : {len(entries)} entrée(s) recalculée(s)")
    print(f"Ancrages comparés : {len(anchors)}")
    if not anchors:
        problems.append("aucun ancrage fourni : une réécriture complète resterait invisible")
    for problem in problems:
        print(f"ÉCART : {problem}")
    print("RÉSULTAT : intègre" if not problems else "RÉSULTAT : ÉCART DÉTECTÉ")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
