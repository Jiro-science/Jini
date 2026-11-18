"""Coffre-fort documentaire (§6.F) : tableaux de cas de policies.vault (public par document)."""

import uuid
from datetime import date

import pytest

from jini.policies.vault import (
    Audience,
    Document,
    Viewer,
    expiry_status,
    may_add,
    may_see,
)

OPS, SALES = uuid.uuid4(), uuid.uuid4()
EMPLOYEE = Viewer(roles=frozenset({"employee"}), departments=frozenset({OPS}))
ASSOCIATE = Viewer(roles=frozenset({"external_shareholder"}))
FINANCE = Viewer(roles=frozenset({"finance"}))
FOUNDER = Viewer(roles=frozenset({"founder"}))
NAMED = Viewer(roles=frozenset({"employee"}))
ADDER = uuid.uuid4()


def doc(
    roles: frozenset[str] = frozenset(),
    deps: frozenset[uuid.UUID] = frozenset(),
    people: frozenset[uuid.UUID] = frozenset(),
    category: str = "contract",
    sensitive: bool = True,
) -> Document:
    audience = Audience(frozenset(roles), frozenset(deps), frozenset(people))
    return Document(category, ADDER, audience, sensitive=sensitive)


@pytest.mark.parametrize(
    ("case", "viewer", "document", "seen"),
    [
        (
            "document courant ouvert à tous",
            EMPLOYEE,
            doc(frozenset({"all"}), category="rccm", sensitive=False),
            True,
        ),
        (
            "document sensible : « tout le monde » n'ouvre rien",
            EMPLOYEE,
            doc(frozenset({"all"})),
            False,
        ),
        (
            "document sensible : « tous les employés » n'ouvre rien",
            EMPLOYEE,
            doc(frozenset({"employee"})),
            False,
        ),
        ("rôle coché", FINANCE, doc(frozenset({"finance"})), True),
        ("rôle non coché", ASSOCIATE, doc(frozenset({"finance"})), False),
        ("pôle coché", EMPLOYEE, doc(deps=frozenset({OPS})), True),
        ("autre pôle", EMPLOYEE, doc(deps=frozenset({SALES})), False),
        ("personne nommée", NAMED, doc(people=frozenset({NAMED.id})), True),
        ("personne non nommée", EMPLOYEE, doc(people=frozenset({NAMED.id})), False),
        ("les fondateurs voient tout", FOUNDER, doc(people=frozenset({NAMED.id})), True),
        ("document de l'entreprise : fondateurs", FOUNDER, doc(), True),
        (
            "ancien document, niveau direction",
            FINANCE,
            Document("contract", ADDER, None, "management"),
            True,
        ),
        (
            "ancien document, niveau fondateurs",
            FINANCE,
            Document("contract", ADDER, None, "founders"),
            False,
        ),
    ],
)
def test_who_sees(case: str, viewer: Viewer, document: Document, seen: bool) -> None:
    assert may_see(viewer, document) is seen, case


CONCERNED = Viewer(roles=frozenset({"employee"}))


def personal(
    people: frozenset[uuid.UUID] = frozenset(), roles: frozenset[str] = frozenset()
) -> Document:
    return Document(
        "employment_contract", ADDER, Audience(roles, frozenset(), people), concerns=CONCERNED.id
    )


@pytest.mark.parametrize(
    ("case", "viewer", "document", "seen"),
    [
        ("la personne concernée", CONCERNED, personal(), True),
        ("un fondateur non choisi ne voit pas", FOUNDER, personal(), False),
        ("un fondateur choisi voit", FOUNDER, personal(people=frozenset({FOUNDER.id})), True),
        ("la finance cochée voit", FINANCE, personal(roles=frozenset({"finance"})), True),
        (
            "« tout le monde » n'ouvre jamais un document personnel",
            EMPLOYEE,
            personal(roles=frozenset({"all"})),
            False,
        ),
        ("qui l'a ajouté", Viewer(id=ADDER, roles=frozenset({"finance"})), personal(), True),
    ],
)
def test_personal_documents_stay_personal(
    case: str, viewer: Viewer, document: Document, seen: bool
) -> None:
    """Porteur, 18/11/2026 : « les infos personnelles doivent le rester »."""
    assert may_see(viewer, document) is seen, case


@pytest.mark.parametrize(
    ("case", "viewer", "category", "roles", "allowed"),
    [
        ("la finance ajoute", FINANCE, "contract", ["president"], True),
        ("un employé n'ajoute rien", EMPLOYEE, "contract", ["all"], False),
        ("un fondateur seul n'ajoute pas", FOUNDER, "statutes", [], False),
        ("rôle inconnu", FINANCE, "contract", ["ami"], False),
        ("catégorie inconnue", FINANCE, "secret", [], False),
        ("pièce d'identité sans personne concernée", FINANCE, "official_id", [], False),
    ],
)
def test_who_adds(
    case: str, viewer: Viewer, category: str, roles: list[str], allowed: bool
) -> None:
    assert may_add(viewer, category, roles).allowed is allowed, case


def test_a_personal_document_is_never_for_everyone() -> None:
    who = uuid.uuid4()
    assert not may_add(FINANCE, "contract", ["all"], who).allowed
    assert may_add(FINANCE, "official_id", ["finance"], who).allowed


@pytest.mark.parametrize(
    ("expires_on", "status"),
    [
        (None, "none"),
        (date(2026, 11, 17), "expired"),
        (date(2026, 11, 18), "expiring"),
        (date(2026, 12, 18), "expiring"),
        (date(2026, 12, 19), "valid"),
    ],
)
def test_expiry(expires_on: date | None, status: str) -> None:
    assert expiry_status(expires_on, date(2026, 11, 18), 30) == status
