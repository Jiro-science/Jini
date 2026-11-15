"""Fichier d'initialisation : lecture, contrôles et prévisualisation (ADR-0022, D34, D30).

Le fichier est en TOML (bibliothèque standard, aucune dépendance) :

    departments = ["Direction", "Finance", "Technique"]

    [[people]]
    given_name = "Awa"
    family_name = "Exemple"
    email = "awa@example.org"
    functions = [{ function = "president", since = 2024-03-01, department = "Direction" }]
    capacities = [{ capacity = "founder", since = 2023-01-15 }]

Tous les contrôles sont faits avant la moindre écriture, et toutes les erreurs sont listées
d'un coup. Les messages désignent une personne par son rang dans le fichier (« personne n°3 »),
jamais par son nom ou son adresse : ils peuvent finir dans un journal.
"""

import hashlib
import re
import tomllib
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from jini.identity.roles import Capacity, Function
from jini.policies.bootstrap import RunMember, can_be_confirmed

MAX_FILE_BYTES = 256 * 1024
MAX_NAME = 80
MAX_EMAIL = 254
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
_TOP_KEYS = {"departments", "people"}
_PERSON_KEYS = {"given_name", "family_name", "email", "functions", "capacities"}
_FUNCTION_KEYS = {"function", "since", "department"}
_CAPACITY_KEYS = {"capacity", "since"}


@dataclass(frozen=True)
class FunctionPlan:
    function: Function
    since: date
    department: str | None


@dataclass(frozen=True)
class CapacityPlan:
    capacity: Capacity
    since: date


@dataclass(frozen=True)
class PersonPlan:
    given_name: str
    family_name: str
    email: str
    functions: tuple[FunctionPlan, ...]
    capacities: tuple[CapacityPlan, ...]


@dataclass(frozen=True)
class Plan:
    file_sha256: bytes
    departments: tuple[str, ...]
    people: tuple[PersonPlan, ...]


class InvalidPlanError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__(f"{len(errors)} erreur(s) dans le fichier d'initialisation")
        self.errors = errors


def _clean(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split())
    return cleaned if 1 <= len(cleaned) <= MAX_NAME else None


def _unknown_keys(where: str, data: Mapping[str, Any], allowed: set[str]) -> list[str]:
    return [f"{where} : clé inconnue « {key} »" for key in sorted(set(data) - allowed)]


def _since(where: str, value: Any, today: date, errors: list[str]) -> date | None:
    # TOML distingue la date (2024-03-01) de la date-heure : seule la date est acceptée.
    if not isinstance(value, date) or hasattr(value, "hour"):
        errors.append(f"{where} : « since » doit être une date (AAAA-MM-JJ)")
        return None
    if value > today:
        errors.append(f"{where} : date dans le futur")
        return None
    return value


def _departments(data: Any, errors: list[str]) -> tuple[str, ...]:
    if not isinstance(data, list):
        errors.append("« departments » doit être une liste de noms de pôles")
        return ()
    names: list[str] = []
    for index, raw in enumerate(data, start=1):
        name = _clean(raw)
        if name is None or len(name) < 2:
            errors.append(f"pôle n°{index} : nom invalide (2 à {MAX_NAME} caractères)")
        elif name.lower() in {n.lower() for n in names}:
            errors.append(f"pôle n°{index} : nom en double")
        else:
            names.append(name)
    return tuple(names)


def _functions(
    where: str, data: Any, departments: set[str], today: date, errors: list[str]
) -> tuple[FunctionPlan, ...]:
    if not isinstance(data, list):
        errors.append(f"{where} : « functions » doit être une liste")
        return ()
    plans: list[FunctionPlan] = []
    for index, raw in enumerate(data, start=1):
        at = f"{where}, fonction n°{index}"
        if not isinstance(raw, dict):
            errors.append(f"{at} : forme invalide")
            continue
        errors.extend(_unknown_keys(at, raw, _FUNCTION_KEYS))
        try:
            function = Function(str(raw.get("function")))
        except ValueError:
            errors.append(f"{at} : fonction inconnue")
            continue
        department = raw.get("department")
        if department is not None:
            department = _clean(department)
            if department is None or department.lower() not in departments:
                errors.append(f"{at} : pôle absent de « departments »")
                continue
            department = department.lower()  # rétabli tel qu'écrit par parse_plan
        if function is Function.DEPARTMENT_HEAD and department is None:
            errors.append(f"{at} : un responsable de pôle doit citer son pôle")
            continue
        since = _since(at, raw.get("since"), today, errors)
        if since is None:
            continue
        plan = FunctionPlan(function, since, department)
        if any(p.function == function and p.department == department for p in plans):
            errors.append(f"{at} : fonction en double")
            continue
        plans.append(plan)
    return tuple(plans)


def _capacities(where: str, data: Any, today: date, errors: list[str]) -> tuple[CapacityPlan, ...]:
    if not isinstance(data, list):
        errors.append(f"{where} : « capacities » doit être une liste")
        return ()
    plans: list[CapacityPlan] = []
    for index, raw in enumerate(data, start=1):
        at = f"{where}, qualité n°{index}"
        if not isinstance(raw, dict):
            errors.append(f"{at} : forme invalide")
            continue
        errors.extend(_unknown_keys(at, raw, _CAPACITY_KEYS))
        try:
            capacity = Capacity(str(raw.get("capacity")))
        except ValueError:
            errors.append(f"{at} : qualité inconnue")
            continue
        since = _since(at, raw.get("since"), today, errors)
        if since is None:
            continue
        if any(p.capacity == capacity for p in plans):
            errors.append(f"{at} : qualité en double")
            continue
        plans.append(CapacityPlan(capacity, since))
    return tuple(plans)


def _person(
    index: int, raw: Any, departments: set[str], today: date, errors: list[str]
) -> PersonPlan | None:
    where = f"personne n°{index}"
    if not isinstance(raw, dict):
        errors.append(f"{where} : forme invalide")
        return None
    errors.extend(_unknown_keys(where, raw, _PERSON_KEYS))
    given_name, family_name = _clean(raw.get("given_name")), _clean(raw.get("family_name"))
    if given_name is None or family_name is None:
        errors.append(f"{where} : prénom et nom obligatoires (1 à {MAX_NAME} caractères)")
    email = raw.get("email")
    if not isinstance(email, str) or len(email) > MAX_EMAIL or not _EMAIL.fullmatch(email):
        errors.append(f"{where} : adresse mail invalide")
        email = None
    functions = _functions(where, raw.get("functions", []), departments, today, errors)
    capacities = _capacities(where, raw.get("capacities", []), today, errors)
    if not functions and not capacities:
        errors.append(f"{where} : au moins une fonction ou une qualité")
    if given_name is None or family_name is None or email is None:
        return None
    return PersonPlan(given_name, family_name, email.lower(), functions, capacities)


def parse_plan(content: bytes, today: date) -> Plan:
    """Lit et contrôle le fichier ; lève `InvalidPlanError` avec toutes les erreurs trouvées."""
    if len(content) > MAX_FILE_BYTES:
        raise InvalidPlanError([f"fichier trop gros (plus de {MAX_FILE_BYTES // 1024} Kio)"])
    try:
        data = tomllib.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        # Le message de tomllib donne la ligne et la colonne, jamais le contenu.
        raise InvalidPlanError([f"fichier illisible : {exc.__class__.__name__}"]) from None

    errors = _unknown_keys("fichier", data, _TOP_KEYS)
    departments = _departments(data.get("departments", []), errors)
    by_lower = {d.lower(): d for d in departments}
    raw_people = data.get("people")
    if not isinstance(raw_people, list) or not raw_people:
        errors.append("« people » doit lister au moins une personne")
        raw_people = []
    people: list[PersonPlan] = []
    for index, raw in enumerate(raw_people, start=1):
        person = _person(index, raw, set(by_lower), today, errors)
        if person is None:
            continue
        if any(p.email == person.email for p in people):
            errors.append(f"personne n°{index} : adresse mail déjà utilisée dans le fichier")
            continue
        # Nom du pôle tel qu'écrit dans « departments ».
        functions = tuple(
            FunctionPlan(f.function, f.since, by_lower[f.department] if f.department else None)
            for f in person.functions
        )
        people.append(
            PersonPlan(
                person.given_name, person.family_name, person.email, functions, person.capacities
            )
        )
    if not errors:
        errors.extend(_organisation_errors(people))
    if errors:
        raise InvalidPlanError(errors)
    return Plan(hashlib.sha256(content).digest(), departments, tuple(people))


def members(people: tuple[PersonPlan, ...] | list[PersonPlan]) -> list[RunMember]:
    """Personnes du fichier sous la forme attendue par `policies` (identifiant = rang)."""
    return [
        RunMember(
            uuid.UUID(int=index),
            frozenset(f.function for f in person.functions),
            frozenset(c.capacity for c in person.capacities),
        )
        for index, person in enumerate(people, start=1)
    ]


def _organisation_errors(people: list[PersonPlan]) -> list[str]:
    errors: list[str] = []
    presidents = [p for p in people if any(f.function is Function.PRESIDENT for f in p.functions)]
    if len(presidents) != 1:
        errors.append(f"il faut exactement un Président ({len(presidents)} trouvé(s))")
    if not any(f.function is Function.FINANCE for p in people for f in p.functions):
        errors.append("la fonction finance doit avoir un titulaire dès l'initialisation (D30)")
    confirmable = can_be_confirmed(members(people))
    if not confirmable.allowed:
        errors.append(f"l'initialisation ne pourrait jamais être confirmée : {confirmable.reason}")
    return errors


def preview(plan: Plan) -> str:
    """Texte affiché à la personne qui lance la commande (jamais journalisé)."""
    lines = [
        f"Empreinte SHA-256 du fichier : {plan.file_sha256.hex()}",
        "",
        f"Pôles ({len(plan.departments)}) : " + (", ".join(plan.departments) or "aucun"),
        "",
        f"Personnes ({len(plan.people)}) :",
    ]
    for person in plan.people:
        lines.append(f"- {person.given_name} {person.family_name} <{person.email}>")
        for f in person.functions:
            where = f" ({f.department})" if f.department else ""
            lines.append(f"    fonction {f.function.value}{where} depuis le {f.since.isoformat()}")
        for c in person.capacities:
            lines.append(f"    qualité {c.capacity.value} depuis le {c.since.isoformat()}")
    lines += [
        "",
        "Les droits resteront en attente jusqu'à la confirmation, dans Jini, du Président et "
        "d'un fondateur (ADR-0022).",
    ]
    return "\n".join(lines)
