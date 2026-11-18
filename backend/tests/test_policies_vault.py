"""Coffre-fort documentaire (§6.F) : tableaux de cas de policies.vault (public par document)."""

import uuid
from datetime import date

import pytest

from jini.policies.vault import (
    Audience,
    Document,
    Viewer,
    audience_for,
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
) -> Document:
    return Document(category, ADDER, Audience(frozenset(roles), frozenset(deps), frozenset(people)))


@pytest.mark.parametrize(
    ("case", "viewer", "document", "seen"),
    [
        ("tout le monde", EMPLOYEE, doc(frozenset({"all"})), True),
        ("rôle coché", FINANCE, doc(frozenset({"finance"})), True),
        ("rôle non coché", ASSOCIATE, doc(frozenset({"finance"})), False),
        ("pôle coché", EMPLOYEE, doc(deps=frozenset({OPS})), True),
        ("autre pôle", EMPLOYEE, doc(deps=frozenset({SALES})), False),
        ("personne nommée", NAMED, doc(people=frozenset({NAMED.id})), True),
        ("personne non nommée", EMPLOYEE, doc(people=frozenset({NAMED.id})), False),
        ("les fondateurs voient tout", FOUNDER, doc(people=frozenset({NAMED.id})), True),
        (
            "pièce d'identité : pas même avec tout le monde coché",
            FINANCE,
            doc(frozenset({"all"}), category="official_id"),
            False,
        ),
        ("pièce d'identité : fondateurs", FOUNDER, doc(category="official_id"), True),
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


def test_the_person_who_added_sees_it_except_an_identity_document() -> None:
    adder = Viewer(id=ADDER, roles=frozenset({"finance"}))
    assert may_see(adder, doc(people=frozenset({NAMED.id})))
    assert not may_see(adder, doc(category="official_id"))


@pytest.mark.parametrize(
    ("case", "viewer", "category", "roles", "allowed"),
    [
        ("la finance ajoute", FINANCE, "contract", ["president"], True),
        ("un employé n'ajoute rien", EMPLOYEE, "contract", ["all"], False),
        ("un fondateur seul n'ajoute pas", FOUNDER, "statutes", [], False),
        ("rôle inconnu", FINANCE, "contract", ["ami"], False),
        ("catégorie inconnue", FINANCE, "secret", [], False),
    ],
)
def test_who_adds(
    case: str, viewer: Viewer, category: str, roles: list[str], allowed: bool
) -> None:
    assert may_add(viewer, category, roles).allowed is allowed, case


def test_an_identity_document_drops_its_audience() -> None:
    wide = Audience(frozenset({"all"}), frozenset({OPS}), frozenset({NAMED.id}))
    assert audience_for("official_id", wide) == Audience()
    assert audience_for("contract", wide) == wide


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
