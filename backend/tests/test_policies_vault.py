"""Coffre-fort documentaire (§6.F) : tableaux de cas de policies.vault (public par document)."""

import uuid
from datetime import date

import pytest

from jini.policies import vault as policy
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
ADMIN = Viewer(roles=frozenset({"tech_admin"}))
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
        # Audit F4 : l'administrateur technique n'a aucun accès métier automatique.
        (
            "administrateur technique : document courant ouvert à tous",
            ADMIN,
            doc(frozenset({"all"}), category="rccm", sensitive=False),
            False,
        ),
        (
            "administrateur technique nommément dans le public",
            ADMIN,
            doc(people=frozenset({ADMIN.id})),
            False,
        ),
        (
            "administrateur technique qui l'a ajouté",
            Viewer(id=ADDER, roles=frozenset({"tech_admin"})),
            doc(frozenset({"all"}), category="rccm", sensitive=False),
            True,
        ),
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


# --- Tâches de lecture (#169) : qui demande, à qui ; la tâche ne donne aucun droit ---

OPS, SALES = uuid.uuid4(), uuid.uuid4()
PRES = policy.Viewer(roles=frozenset({"president"}))
FIN = policy.Viewer(roles=frozenset({"finance"}))
HEAD = policy.Viewer(roles=frozenset({"department_head"}), departments=frozenset({OPS}))
AUTHOR = policy.Viewer(roles=frozenset({"employee"}), departments=frozenset({SALES}))
OPS_EMP = policy.Viewer(roles=frozenset({"employee"}), departments=frozenset({OPS}))
SALES_EMP = policy.Viewer(roles=frozenset({"employee"}), departments=frozenset({SALES}))
OUTSIDER = policy.Viewer(roles=frozenset({"employee"}))
# Procédure ouverte aux pôles Opérations et Commercial : l'employé sans pôle ne la voit pas.
PROCEDURE = policy.Document(
    "other",
    AUTHOR.id,
    policy.Audience(roles=frozenset({"president", "finance"}), departments=frozenset({OPS, SALES})),
    sensitive=False,
)


@pytest.mark.parametrize(
    ("case", "requester", "headed", "target", "allowed"),
    [
        ("le Président à un employé qui voit le document", PRES, set(), OPS_EMP, True),
        ("la finance aussi", FIN, set(), SALES_EMP, True),
        ("la personne qui a ajouté le document", AUTHOR, set(), OPS_EMP, True),
        ("un responsable, pour son pôle", HEAD, {OPS}, OPS_EMP, True),
        ("un responsable, hors de son pôle", HEAD, {OPS}, SALES_EMP, False),
        ("un employé, jamais", OPS_EMP, set(), SALES_EMP, False),
        ("à qui ne voit pas le document : refusé", PRES, set(), OUTSIDER, False),
        ("à soi-même : refusé", PRES, set(), PRES, False),
        ("sans voir le document soi-même : refusé", OUTSIDER, set(), OPS_EMP, False),
    ],
)
def test_who_may_ask_whom_to_read(
    case: str,
    requester: policy.Viewer,
    headed: set[uuid.UUID],
    target: policy.Viewer,
    allowed: bool,
) -> None:
    decision = policy.may_request_reading(requester, frozenset(headed), PROCEDURE, target)
    assert decision.allowed is allowed, case


@pytest.mark.parametrize(
    ("today", "read", "expected"),
    [
        (date(2026, 12, 20), False, None),
        (date(2026, 12, 22), False, "remind"),
        (date(2026, 12, 24), False, "remind"),
        (date(2026, 12, 25), False, "overdue"),
        (date(2026, 12, 25), True, None),
    ],
)
def test_reading_follow_up(today: date, read: bool, expected: str | None) -> None:
    assert policy.reading_follow_up(date(2026, 12, 24), today, read) == expected
