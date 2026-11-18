"""Circuits de validation réglables (porteur, 18/11/2026 : « beaucoup plus de choses
paramétrables », « le mode de validation, combien de personnes »).

Un circuit est une suite d'**étapes**. Chaque étape dit :
- **qui** valide : une liste de rôles par ordre de recours (`pools`) ; le premier rôle qui a
  quelqu'un d'éligible fournit les valideurs ;
- **combien** de personnes différentes doivent valider à cette étape (`count`, 1 à 3) ;
- si elle ne s'applique **qu'au-dessus du seuil** du circuit (`above_threshold`).

Les valeurs par défaut reproduisent exactement les circuits de la SPEC (§5.2, §5.3) : rien n'est
à régler pour démarrer. Les garde-fous ne se règlent pas : personne ne valide sa propre opération
ni deux fois ; personne d'éligible → blocage et alerte, jamais de validation automatique.

Interface pure ; tests/test_policies_circuits.py en est la spécification (D24).
"""

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass

# Rôles qu'une étape peut mobiliser. `department_head` : le responsable du pôle concerné.
POOLS = ("department_head", "finance", "president", "general_manager", "founder")
# Rôles possibles par circuit : le directeur général n'a pas d'accès au capital (droits à
# préciser avec les nouveaux statuts, SPEC §15) ; le capital n'a pas de pôle.
CIRCUIT_POOLS = {
    "expense": POOLS,
    "capital": ("finance", "president", "founder"),
}
MAX_STEPS = 4
MAX_COUNT = 3


@dataclass(frozen=True)
class Step:
    pools: tuple[str, ...]
    count: int = 1
    above_threshold: bool = False
    # Rôle vide : passer au suivant. Faux pour reproduire une étape qui bloque sans titulaire.
    fallback_if_empty: bool = True


def make_step(pools: tuple[str, ...], count: int = 1, above_threshold: bool = False) -> Step:
    """Étape réglée par le Président. Comme dans la SPEC (§5.3), une étape « au-dessus du
    seuil » bloque si son premier rôle n'a personne, au lieu de passer au suivant ; les autres
    étapes passent au rôle suivant."""
    return Step(pools, count, above_threshold, fallback_if_empty=not above_threshold)


@dataclass(frozen=True)
class Rules:
    steps: tuple[Step, ...]
    # True : un rôle dont un membre est déjà impliqué (auteur, partie, valideur précédent) est
    # sauté en entier (dépenses, §5.3) ; False : seule la personne impliquée est écartée (§5.2).
    skip_conflicted_pool: bool = True


def eligible(
    step: Step,
    holders: Mapping[str, frozenset[uuid.UUID]],
    involved: frozenset[uuid.UUID],
    rules: Rules,
) -> frozenset[uuid.UUID]:
    """Personnes qui peuvent valider cette étape (vide : blocage)."""
    for index, pool in enumerate(step.pools):
        members = holders.get(pool, frozenset())
        last = index == len(step.pools) - 1
        if rules.skip_conflicted_pool and members & involved and not last:
            continue
        candidates = members - involved
        if candidates:
            return candidates
        if not last and (step.fallback_if_empty or members & involved):
            continue
        return frozenset()
    return frozenset()


@dataclass(frozen=True)
class Progress:
    """Où en est un circuit : étape attendue, valideurs possibles, ou terminé."""

    done: bool
    waiting: frozenset[uuid.UUID]


def progress(
    rules: Rules,
    holders: Mapping[str, frozenset[uuid.UUID]],
    author_or_parties: frozenset[uuid.UUID],
    approvals: tuple[uuid.UUID, ...],
    above_threshold: bool,
) -> Progress:
    """Parcourt les étapes applicables ; chaque étape consomme `count` validations."""
    used = 0
    for step in rules.steps:
        if step.above_threshold and not above_threshold:
            continue
        before = frozenset(approvals[:used])
        # Le rôle de l'étape se choisit avec les personnes impliquées avant elle.
        pool = eligible(step, holders, author_or_parties | before, rules)
        taken = approvals[used : used + step.count]
        if len(taken) < step.count:
            return Progress(False, pool - frozenset(taken))
        used += step.count
    return Progress(True, frozenset())


def validate(rules: Rules, allowed: tuple[str, ...] = POOLS) -> str | None:
    """Motif de refus d'un réglage de circuit, ou None s'il est acceptable."""
    if not 1 <= len(rules.steps) <= MAX_STEPS:
        return f"De 1 à {MAX_STEPS} étapes"
    for step in rules.steps:
        if not step.pools or len(set(step.pools)) != len(step.pools):
            return "Chaque étape a au moins un rôle, sans doublon"
        if any(pool not in allowed for pool in step.pools):
            return "Rôle inconnu"
        if not 1 <= step.count <= MAX_COUNT:
            return f"De 1 à {MAX_COUNT} personnes par étape"
    if rules.steps[0].above_threshold:
        return "La première étape s'applique toujours"
    return None


def dumps(rules: Rules) -> str:
    return json.dumps(
        {
            "steps": [
                {
                    "pools": list(s.pools),
                    "count": s.count,
                    "above_threshold": s.above_threshold,
                }
                for s in rules.steps
            ]
        },
        sort_keys=True,
    )


def loads(raw: str, base: Rules) -> Rules | None:
    """Réglage enregistré → règles (la sémantique du circuit vient de `base`) ; None si
    illisible ou invalide."""
    try:
        data = json.loads(raw)
        steps = tuple(
            make_step(
                tuple(str(p) for p in item["pools"]),
                int(item["count"]),
                bool(item["above_threshold"]),
            )
            for item in data["steps"]
        )
    except (ValueError, KeyError, TypeError):
        return None
    rules = Rules(steps, base.skip_conflicted_pool)
    return rules if validate(rules) is None else None
