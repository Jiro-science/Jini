"""Journal d'audit chaîné (ticket #13, D4, D42, D48, SPEC §4.3 et §10.4).

Couture 3 : la vérification recalcule la chaîne ; on la teste en falsifiant la base
directement, avec un rôle privilégié (le propriétaire des tables), comme le ferait root.
Chaque test écrit dans sa propre chaîne, nettoyée ensuite par le rôle des migrations.
"""

import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from jini.audit.journal import Category, Context, record_event
from jini.audit.verify import VerificationResult, verify_chain

ACTOR = uuid.uuid4()


@pytest.fixture
def chain(migrator_engine: Engine) -> Iterator[str]:
    name = f"test-{uuid.uuid4().hex[:12]}"
    yield name
    with migrator_engine.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM jini.audit_event_contexts WHERE event_id IN "
                "(SELECT id FROM jini.audit_events WHERE chain = :chain)"
            ),
            {"chain": name},
        )
        connection.execute(
            text("DELETE FROM jini.audit_events WHERE chain = :chain"), {"chain": name}
        )


@pytest.fixture
def write(app_engine: Engine, chain: str) -> Callable[..., uuid.UUID]:
    def record(**fields: object) -> uuid.UUID:
        with Session(app_engine) as db, db.begin():
            event = record_event(
                db,
                chain=chain,
                category=Category.SECURITY,
                action=str(fields.pop("action", "session.opened")),
                actor_id=ACTOR,
                resource_type="session",
                resource_id=uuid.uuid4(),
                occurred_at=datetime.now(UTC),
                **fields,  # type: ignore[arg-type]
            )
            return event.id

    return record


def _verify(app_engine: Engine, chain: str) -> VerificationResult:
    with app_engine.connect() as connection:
        return verify_chain(connection, chain)


def test_chained_entries_verify(
    app_engine: Engine, chain: str, write: Callable[..., uuid.UUID]
) -> None:
    write(after={"status": "active"})
    write(action="session.closed", before={"status": "active"}, after={"status": "ended"})
    write(rationale="Fin de mission", context=Context(ip_address="203.0.113.5", user_agent="UA"))

    result = _verify(app_engine, chain)

    assert result.ok and result.count == 3


def test_app_role_cannot_rewrite_or_erase_the_journal(
    app_engine: Engine, write: Callable[..., uuid.UUID]
) -> None:
    write()
    for query in (
        "UPDATE jini.audit_events SET action = 'pirate'",
        "DELETE FROM jini.audit_events",
        "TRUNCATE jini.audit_events",
        "UPDATE jini.audit_event_contexts SET ip_address = '0.0.0.0'",
        "DELETE FROM jini.audit_event_contexts",
    ):
        with app_engine.connect() as connection, pytest.raises(ProgrammingError):
            connection.execute(text(query))


@pytest.mark.parametrize(
    "tampering",
    [
        'UPDATE jini.audit_events SET after = \'{"status": "forged"}\' '
        "WHERE chain = :chain AND sequence = 2",
        "UPDATE jini.audit_events SET actor_id = gen_random_uuid() "
        "WHERE chain = :chain AND sequence = 2",
        "UPDATE jini.audit_events SET occurred_at = occurred_at - interval '1 day' "
        "WHERE chain = :chain AND sequence = 2",
        "DELETE FROM jini.audit_events WHERE chain = :chain AND sequence = 2",
        "UPDATE jini.audit_events SET sequence = sequence + 10 "
        "WHERE chain = :chain AND sequence = 3",
    ],
    ids=["contenu", "acteur", "date", "suppression", "trou"],
)
def test_direct_tampering_is_detected(
    app_engine: Engine,
    migrator_engine: Engine,
    chain: str,
    write: Callable[..., uuid.UUID],
    tampering: str,
) -> None:
    for status in ("a", "b", "c"):
        write(after={"status": status})
    assert _verify(app_engine, chain).ok

    # Falsification directe par un rôle privilégié (propriétaire des tables), comme root.
    with migrator_engine.begin() as connection:
        connection.execute(text(tampering), {"chain": chain})

    result = _verify(app_engine, chain)
    assert not result.ok
    assert result.first_bad_sequence in (2, 3)


def test_concurrent_writes_never_fork_the_chain(
    app_engine: Engine, chain: str, write: Callable[..., uuid.UUID]
) -> None:
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            for _ in range(5):
                write()
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    result = _verify(app_engine, chain)
    assert result.ok and result.count == 40


@pytest.mark.parametrize(
    "fields",
    [
        {"after": {"email": "marie@example.com"}},
        {"after": {"name": "Marie Dupont"}},
        {"before": {"iban": "GA21 4002 1010 0320 0189 0020 126"}},
        {"after": {"Nested": {"a": 1}}},
        {"action": "Connexion de Marie"},
    ],
    ids=["mail", "nom", "rib", "imbrique", "action-libre"],
)
def test_personal_data_never_enters_the_chain(
    write: Callable[..., uuid.UUID], fields: dict[str, object]
) -> None:
    with pytest.raises(ValueError):
        write(**fields)


def test_ip_and_device_are_kept_outside_the_chain(
    app_engine: Engine, migrator_engine: Engine, chain: str, write: Callable[..., uuid.UUID]
) -> None:
    write(context=Context(ip_address="203.0.113.5", user_agent="Navigateur"))
    # Purger l'adresse IP (conservation 12 mois, ADR-0010) ne casse pas la chaîne.
    with migrator_engine.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM jini.audit_event_contexts WHERE event_id IN "
                "(SELECT id FROM jini.audit_events WHERE chain = :chain)"
            ),
            {"chain": chain},
        )

    assert _verify(app_engine, chain).ok


def test_system_audit_event_can_have_no_human_actor(
    app_engine: Engine, chain: str
) -> None:
    """Un import technique peut être tracé sans prétendre qu'un humain a agi."""
    with Session(app_engine) as db, db.begin():
        event = record_event(
            db,
            chain=chain,
            category=Category.BUSINESS,
            action="demo.fixture.imported",
            actor_id=None,
            resource_type="demo_fixture",
            resource_id=uuid.uuid4(),
            occurred_at=datetime.now(UTC),
            rationale="Préchargement du jeu fictif de démonstration",
        )
        assert event.actor_id is None

    result = _verify(app_engine, chain)
    assert result.ok and result.count == 1
