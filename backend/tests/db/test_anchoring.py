"""Ancrage hors du serveur et vérification contre les ancrages (#14, D13, RG-32, ADR-0025).

Bucket en mémoire (verrouillé comme le vrai : une clé ne se réécrit pas), mails en mémoire,
vraie base. Chaque test travaille sur une chaîne dédiée, nettoyée ensuite.
"""

import json
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, hashed_fields, record_event
from jini.audit.models import AuditEvent
from jini.config import Settings
from jini.integrity.anchoring import (
    anchor,
    anchor_if_requested,
    anchor_requested,
    founder_emails,
    request_anchor,
    verify_against_anchors,
)
from jini.integrity.check import check
from jini.integrity.export import export_lines
from jini.integrity.hashing import entry_hash
from jini.integrity.offline import check_chains, compare
from jini.integrity.storage import MemoryAnchorStore
from jini.mail import MemorySender


def _clean_anchors(migrator_engine: Engine) -> None:
    with migrator_engine.begin() as connection:
        connection.execute(text("DELETE FROM jini.integrity_anchors"))
        connection.execute(text("DELETE FROM jini.anchor_requests"))


@pytest.fixture
def chain(migrator_engine: Engine, migrated_db: None) -> Iterator[str]:
    name = f"test-{uuid.uuid4().hex[:12]}"
    _clean_anchors(migrator_engine)
    yield name
    _clean_anchors(migrator_engine)
    with migrator_engine.begin() as connection:
        connection.execute(
            text("DELETE FROM jini.audit_events WHERE chain = :chain"), {"chain": name}
        )


@pytest.fixture
def write(app_engine: Engine, chain: str) -> Callable[[int], None]:
    def record(count: int) -> None:
        for _ in range(count):
            with Session(app_engine) as db, db.begin():
                record_event(
                    db,
                    chain=chain,
                    category=Category.SECURITY,
                    action="session.opened",
                    actor_id=uuid.uuid4(),
                    resource_type="session",
                    resource_id=uuid.uuid4(),
                    occurred_at=datetime.now(UTC),
                )

    return record


@pytest.fixture
def founder(migrator_engine: Engine, migrated_db: None) -> Iterator[Callable[..., str]]:
    """Un fondateur actif avec son adresse ; `ended=True` : qualité terminée."""
    created: list[uuid.UUID] = []

    def make(ended: bool = False) -> str:
        email = f"fondateur-{uuid.uuid4().hex[:8]}@example.org"
        now = datetime.now(UTC)
        with migrator_engine.begin() as c:
            user_id = c.execute(
                text(
                    "INSERT INTO jini.users (idp_subject, status) VALUES (:s, 'active') "
                    "RETURNING id"
                ),
                {"s": f"zitadel-{uuid.uuid4().hex}"},
            ).scalar_one()
            c.execute(
                text(
                    "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                    "VALUES (:u, 'Awa', 'Exemple', :e)"
                ),
                {"u": user_id, "e": email},
            )
            c.execute(
                text(
                    "INSERT INTO jini.capacity_assignments (user_id, capacity, started_at, "
                    "ended_at) VALUES (:u, 'founder', :start, :end)"
                ),
                {
                    "u": user_id,
                    "start": now - timedelta(days=30),
                    "end": now - timedelta(days=1) if ended else None,
                },
            )
        created.append(user_id)
        return email

    yield make
    with migrator_engine.begin() as c:
        for user_id in created:
            for table in ("capacity_assignments", "person_profiles"):
                c.execute(
                    text(f"DELETE FROM jini.{table} WHERE user_id = :u"),  # noqa: S608 (nom fixe)
                    {"u": user_id},
                )
            c.execute(text("DELETE FROM jini.users WHERE id = :u"), {"u": user_id})


def _head(engine: Engine, chain: str) -> tuple[int, bytes]:
    with engine.connect() as c:
        row = c.execute(
            text(
                "SELECT sequence, hash FROM jini.audit_events WHERE chain = :c "
                "ORDER BY sequence DESC LIMIT 1"
            ),
            {"c": chain},
        ).one()
    return int(row[0]), bytes(row[1])


def _rewrite(migrator_engine: Engine, chain: str, action: str) -> None:
    """Réécriture complète et cohérente : ce qu'un attaquant maître de la base ferait. Chaque
    entrée est modifiée puis toutes les empreintes sont recalculées."""
    with Session(migrator_engine) as db, db.begin():
        events = (
            db.query(AuditEvent).filter(AuditEvent.chain == chain).order_by(AuditEvent.sequence)
        )
        previous = bytes(32)
        for event in events:
            event.action = action
            event.previous_hash = previous
            event.hash = entry_hash(hashed_fields(event))
            previous = event.hash


def test_anchor_writes_bucket_rows_and_mails_founders(
    app_engine: Engine, settings: Settings, chain: str, write: Any, founder: Any
) -> None:
    write(3)
    # Une entrée dans la chaîne « audit » : seules les chaînes connues des mails y figurent.
    with Session(app_engine) as db, db.begin():
        record_event(
            db,
            category=Category.SECURITY,
            action="session.opened",
            actor_id=uuid.uuid4(),
            resource_type="session",
            resource_id=uuid.uuid4(),
            occurred_at=datetime.now(UTC),
        )
    alice, retired = founder(), founder(ended=True)
    store, sender = MemoryAnchorStore(), MemorySender(settings)
    at = datetime.now(UTC)

    outcome = anchor(app_engine, store, sender, at, "daily")

    assert outcome is not None
    document = json.loads(store.objects[outcome.object_key])
    assert document["trigger"] == "daily"
    anchored = {c["chain"]: c for c in document["chains"]}
    sequence, digest = _head(app_engine, chain)
    assert anchored[chain] == {"chain": chain, "sequence": sequence, "hash": digest.hex()}
    # Les fondateurs actifs seulement ; un mail par chaîne connue des mails (ici « audit »).
    with Session(app_engine) as db:
        founders = founder_emails(db, at)
    assert alice in founders and retired not in founders
    audit_mails = [m for m in sender.sent if "journal d'audit" in m.subject]
    assert len(audit_mails) == 1
    assert alice in audit_mails[0].recipients and retired not in audit_mails[0].recipients
    with app_engine.connect() as c:
        rows = c.execute(
            text("SELECT chain, sequence FROM jini.integrity_anchors WHERE run_id = :r"),
            {"r": outcome.run_id},
        ).all()
    assert (chain, sequence) in [(r[0], r[1]) for r in rows]


def test_anchor_document_has_no_personal_data(
    app_engine: Engine, settings: Settings, chain: str, write: Any
) -> None:
    write(1)
    store = MemoryAnchorStore()
    outcome = anchor(app_engine, store, MemorySender(settings), datetime.now(UTC), "daily")
    assert outcome is not None
    document = json.loads(store.objects[outcome.object_key])
    assert set(document) == {"format", "run_id", "anchored_at", "trigger", "chains"}
    assert all(set(c) == {"chain", "sequence", "hash"} for c in document["chains"])


def test_immediate_request_is_anchored_once(
    app_engine: Engine, settings: Settings, chain: str, write: Any
) -> None:
    write(1)
    store, sender = MemoryAnchorStore(), MemorySender(settings)
    with Session(app_engine) as db, db.begin():
        assert not anchor_requested(db)
        request_anchor(db, "bootstrap.executed", datetime.now(UTC))
    with Session(app_engine) as db:
        assert anchor_requested(db)

    first = anchor_if_requested(app_engine, store, sender, datetime.now(UTC))
    again = anchor_if_requested(app_engine, store, sender, datetime.now(UTC))

    assert first is not None
    assert again is None
    with app_engine.connect() as c:
        trigger = c.execute(
            text("SELECT DISTINCT trigger FROM jini.integrity_anchors WHERE run_id = :r"),
            {"r": first.run_id},
        ).scalar_one()
    assert trigger == "immediate"


@pytest.mark.parametrize("reason", ["Bootstrap", "contient des espaces", "", "x" * 65])
def test_request_reason_must_be_a_code(app_engine: Engine, reason: str) -> None:
    with Session(app_engine) as db, pytest.raises(ValueError):
        request_anchor(db, reason, datetime.now(UTC))


def test_verification_passes_when_nothing_changed(
    app_engine: Engine, settings: Settings, chain: str, write: Any, founder: Any
) -> None:
    write(2)
    founder()
    store, sender = MemoryAnchorStore(), MemorySender(settings)
    anchor(app_engine, store, sender, datetime.now(UTC), "daily")
    write(2)  # des entrées après l'ancrage : normal
    alerts_before = len(sender.sent)

    assert verify_against_anchors(app_engine, store, sender, datetime.now(UTC)) == []
    assert len(sender.sent) == alerts_before


def test_complete_rewrite_is_detected_by_the_anchors(
    app_engine: Engine,
    migrator_engine: Engine,
    settings: Settings,
    chain: str,
    write: Any,
    founder: Any,
) -> None:
    """La vérification seule ne voit pas une réécriture cohérente ; les ancrages, si (D13)."""
    write(3)
    alice = founder()
    store, sender = MemoryAnchorStore(), MemorySender(settings)
    anchor(app_engine, store, sender, datetime.now(UTC), "daily")
    _rewrite(migrator_engine, chain, "session.closed")
    sent_before = len(sender.sent)

    problems = verify_against_anchors(app_engine, store, sender, datetime.now(UTC))

    assert problems == [f"chaîne {chain} : entrée n°3 différente de l'ancrage"]
    alert = sender.sent[sent_before:]
    assert len(alert) == 1 and alice in alert[0].recipients
    # Mail d'alerte sans donnée : ni chaîne, ni numéro, ni empreinte.
    assert chain not in alert[0].text and "n°3" not in alert[0].text


def test_falsified_entry_is_detected_and_never_anchored(
    app_engine: Engine,
    migrator_engine: Engine,
    settings: Settings,
    chain: str,
    write: Any,
    founder: Any,
) -> None:
    write(3)
    founder()
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "UPDATE jini.audit_events SET action = 'session.closed' "
                "WHERE chain = :c AND sequence = 2"
            ),
            {"c": chain},
        )
    store, sender = MemoryAnchorStore(), MemorySender(settings)

    assert anchor(app_engine, store, sender, datetime.now(UTC), "daily") is None
    assert store.objects == {}
    assert len(sender.sent) == 1  # l'alerte, pas d'ancrage
    problems = verify_against_anchors(app_engine, store, sender, datetime.now(UTC))
    assert problems == [f"chaîne {chain} cassée à l'entrée 2 (contenu modifié)"]


def test_anchor_missing_from_bucket_is_reported(
    app_engine: Engine, settings: Settings, chain: str, write: Any
) -> None:
    write(1)
    store, sender = MemoryAnchorStore(), MemorySender(settings)
    outcome = anchor(app_engine, store, sender, datetime.now(UTC), "daily")
    assert outcome is not None
    emptied = MemoryAnchorStore()  # même base, bucket vidé : impossible avec le verrou

    problems = verify_against_anchors(app_engine, emptied, sender, datetime.now(UTC))

    assert problems == [f"ancrage {outcome.object_key} absent du bucket"]


def test_offline_verification_from_an_export(
    app_engine: Engine, migrator_engine: Engine, settings: Settings, chain: str, write: Any
) -> None:
    """Hors du serveur : export de la base, empreinte reçue par mail, vérificateur autonome."""
    write(3)
    sequence, digest = _head(app_engine, chain)
    mailed = [(chain, sequence, digest.hex(), "mail")]
    with app_engine.connect() as c:
        lines = list(export_lines(c))
    hashes, problems = check_chains(lines)
    assert problems == []
    assert compare(hashes, mailed) == []

    _rewrite(migrator_engine, chain, "session.closed")
    with app_engine.connect() as c:
        rewritten = list(export_lines(c))
    hashes, problems = check_chains(rewritten)
    assert problems == []  # réécriture cohérente : seule la comparaison la voit
    assert compare(hashes, mailed) == [
        f"mail : chaîne {chain}, n°{sequence} différente de l'ancrage"
    ]


def test_restored_state_tolerates_newer_anchors_but_not_rewrites(
    app_engine: Engine,
    migrator_engine: Engine,
    settings: Settings,
    chain: str,
    write: Any,
) -> None:
    """Contrôle après restauration (#25) : un ancrage postérieur à l'état restauré signale une
    perte de données depuis la sauvegarde, pas une falsification ; une réécriture reste un écart."""
    write(2)
    store, sender = MemoryAnchorStore(), MemorySender(settings)
    anchor(app_engine, store, sender, datetime.now(UTC), "daily")
    write(1)
    anchor(app_engine, store, sender, datetime.now(UTC), "daily")
    # « Restauration » d'un état antérieur : la dernière entrée a disparu.
    with migrator_engine.begin() as c:
        c.execute(
            text("DELETE FROM jini.audit_events WHERE chain = :c AND sequence = 3"), {"c": chain}
        )

    report = check(app_engine, store)
    assert report.problems == [] and report.newer >= 1 and report.chains[chain] == 2

    _rewrite(migrator_engine, chain, "session.closed")
    rewritten = check(app_engine, store)
    assert f"chaîne {chain} : n°2 différente de l'ancrage" in rewritten.problems
