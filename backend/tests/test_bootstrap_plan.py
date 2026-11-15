"""Fichier d'initialisation : lecture et contrôles avant toute écriture (ADR-0022, D30, D34)."""

import hashlib
from datetime import date

import pytest

from jini.bootstrap.plan import InvalidPlanError, parse_plan, preview
from jini.identity.roles import Capacity, Function

TODAY = date(2026, 11, 15)

VALID = """
departments = ["Direction", "Finance", "Technique"]

[[people]]
given_name = "Awa"
family_name = "Président"
email = "Awa@Example.org"
functions = [{ function = "president", since = 2024-03-01, department = "direction" }]
capacities = [{ capacity = "founder", since = 2023-01-15 }]

[[people]]
given_name = "Bilal"
family_name = "Fondateur"
email = "bilal@example.org"
capacities = [{ capacity = "founder", since = 2023-01-15 }]

[[people]]
given_name = "Chloé"
family_name = "Finance"
email = "chloe@example.org"
functions = [{ function = "finance", since = 2025-06-01, department = "Finance" }]

[[people]]
given_name = "Dimitri"
family_name = "Admin"
email = "dimitri@example.org"
functions = [{ function = "tech_admin", since = 2026-11-01 }]
"""


def test_valid_file_is_read() -> None:
    plan = parse_plan(VALID.encode(), TODAY)
    assert plan.file_sha256 == hashlib.sha256(VALID.encode()).digest()
    assert plan.departments == ("Direction", "Finance", "Technique")
    president = plan.people[0]
    assert president.email == "awa@example.org"
    assert president.functions[0].function is Function.PRESIDENT
    # Le pôle cité est rétabli tel qu'écrit dans « departments ».
    assert president.functions[0].department == "Direction"
    assert president.capacities[0].capacity is Capacity.FOUNDER
    assert president.capacities[0].since == date(2023, 1, 15)


def test_preview_shows_digest_and_pending_rights() -> None:
    plan = parse_plan(VALID.encode(), TODAY)
    text = preview(plan)
    assert plan.file_sha256.hex() in text
    assert "fonction president (Direction) depuis le 2024-03-01" in text
    assert "en attente" in text


def _replace(old: str, new: str) -> bytes:
    assert old in VALID
    return VALID.replace(old, new, 1).encode()


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (_replace("since = 2024-03-01", "since = 2026-12-01"), "date dans le futur"),
        (_replace("since = 2024-03-01", "since = 2024-03-01T10:00:00"), "doit être une date"),
        (_replace('function = "finance"', 'function = "treasurer"'), "fonction inconnue"),
        (
            _replace('capacity = "founder", since = 2023', 'capacity = "boss", since = 2023'),
            "qualité inconnue",
        ),
        (
            _replace('email = "bilal@example.org"', 'email = "AWA@example.org"'),
            "adresse mail déjà utilisée",
        ),
        (
            _replace('email = "bilal@example.org"', 'email = "pas-une-adresse"'),
            "adresse mail invalide",
        ),
        (_replace('department = "Finance"', 'department = "Ventes"'), "pôle absent"),
        (
            _replace(
                'function = "finance", since = 2025-06-01, department = "Finance"',
                'function = "department_head", since = 2025-06-01',
            ),
            "doit citer son pôle",
        ),
        (
            _replace('given_name = "Bilal"', 'given_name = "Bilal"\nnickname = "B"'),
            "clé inconnue « nickname »",
        ),
        (
            _replace('departments = ["Direction",', 'departments = ["direction", "Direction",'),
            "nom en double",
        ),
        (_replace('given_name = "Bilal"', 'given_name = "  "'), "prénom et nom obligatoires"),
        # Organisation : un Président, une finance (D30), un fondateur pour confirmer.
        (_replace('function = "finance"', 'function = "president"'), "exactement un Président"),
        (
            _replace('function = "president"', 'function = "general_manager"'),
            "exactement un Président",
        ),
        (_replace('function = "finance"', 'function = "employee"'), "fonction finance"),
        (
            # Le seul fondateur autre que le Président devient associé extérieur.
            _replace(
                'bilal@example.org"\ncapacities = [{ capacity = "founder"',
                'bilal@example.org"\ncapacities = [{ capacity = "external_shareholder"',
            ),
            "ne pourrait jamais être confirmée",
        ),
        (b"people = []", "au moins une personne"),
        (b"[[people]\n", "fichier illisible"),
        (b"\xff\xfe", "fichier illisible"),
        (b"#" * (256 * 1024 + 1), "fichier trop gros"),
    ],
)
def test_invalid_files_are_refused(content: bytes, expected: str) -> None:
    with pytest.raises(InvalidPlanError) as refused:
        parse_plan(content, TODAY)
    assert any(expected in error for error in refused.value.errors), refused.value.errors


def test_person_without_any_role_is_refused() -> None:
    content = (
        VALID + '\n[[people]]\ngiven_name = "Eve"\nfamily_name = "X"\nemail = "eve@example.org"\n'
    )
    with pytest.raises(InvalidPlanError) as refused:
        parse_plan(content.encode(), TODAY)
    assert refused.value.errors == ["personne n°5 : au moins une fonction ou une qualité"]


def test_errors_never_contain_names_or_addresses() -> None:
    content = _replace('email = "bilal@example.org"', 'email = "bilal@@example.org"')
    with pytest.raises(InvalidPlanError) as refused:
        parse_plan(content, TODAY)
    text = " ".join(refused.value.errors)
    assert "bilal" not in text.lower() and "Fondateur" not in text
    assert "personne n°2" in text
