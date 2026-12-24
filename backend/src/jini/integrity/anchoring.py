"""Ancrage hors du serveur et vérification contre les ancrages (D13, RG-32, ADR-0025).

- `anchor` : vérifie les chaînes, puis écrit la tête de chacune (numéro, empreinte) dans le bucket
  verrouillé, la garde dans `integrity_anchors` et l'envoie aux fondateurs. Une chaîne cassée
  n'est jamais ancrée : alerte à la place.
- `request_anchor` : demande d'ancrage immédiat, dans la transaction de l'événement concerné ;
  le worker la traite à la minute suivante (`anchor_if_requested`).
- `verify_against_anchors` : recalcule les chaînes et compare chaque ancrage du bucket à l'entrée
  de même numéro. Une réécriture complète et cohérente de la base y est visible. Alerte aux
  fondateurs seulement en cas d'écart.

Aucune donnée personnelle dans un ancrage : des noms de chaîne, des numéros, des empreintes.
"""

import json
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine, exists, func, select
from sqlalchemy.orm import Session

from jini.audit.models import AuditEvent
from jini.audit.verify import VerificationResult, verify_all
from jini.bootstrap.status import status_of
from jini.identity.models import CapacityAssignment, User
from jini.identity.roles import Capacity
from jini.integrity.hashing import GENESIS, canonical
from jini.integrity.models import AnchorRequest, IntegrityAnchor
from jini.integrity.storage import PREFIX, AnchorStore
from jini.mail import (
    ChainName,
    Digest,
    JiniPath,
    MailSender,
    MailSendError,
    NotificationAction,
    NotificationTitle,
    SequenceNumber,
    UtcTimestamp,
)
from jini.mail import (
    IntegrityAnchor as AnchorMail,
)
from jini.organisation.models import PersonProfile
from jini.policies.bootstrap import RunStatus

logger = logging.getLogger("jini.integrity")

FORMAT_VERSION = 1
ALERT_PATH = JiniPath("/account")
_REASON = re.compile(r"^[a-z][a-z0-9_.]{0,63}$")


@dataclass(frozen=True)
class Head:
    chain: str
    sequence: int
    hash: bytes


@dataclass(frozen=True)
class AnchorOutcome:
    run_id: uuid.UUID
    object_key: str
    heads: tuple[Head, ...]
    mails_sent: int


def request_anchor(db: Session, reason: str, at: datetime) -> None:
    """Demande un ancrage immédiat (RG-32), validée avec la transaction de l'appelant."""
    if not _REASON.fullmatch(reason):
        raise ValueError("Ancrage : motif attendu sous forme de code")
    db.add(AnchorRequest(reason=reason, requested_at=at))


def anchor_document(
    run_id: uuid.UUID, at: datetime, trigger: str, heads: tuple[Head, ...]
) -> bytes:
    """Forme canonique (JSON trié et compact) : relisible et vérifiable hors du serveur."""
    return canonical(
        {
            "format": FORMAT_VERSION,
            "run_id": str(run_id),
            "anchored_at": at.astimezone(UTC).isoformat(timespec="microseconds"),
            "trigger": trigger,
            "chains": [
                {"chain": h.chain, "sequence": h.sequence, "hash": h.hash.hex()} for h in heads
            ],
        }
    )


def object_key(run_id: uuid.UUID, at: datetime) -> str:
    """Clé neuve à chaque ancrage, triée dans le temps :
    `anchors/AAAA/MM/JJ/<instant>-<id>.json`."""
    instant = at.astimezone(UTC)
    return f"{PREFIX}{instant:%Y/%m/%d}/{instant:%Y%m%dT%H%M%S%fZ}-{run_id}.json"


def founder_emails(db: Session, at: datetime) -> list[str]:
    """Adresses des fondateurs actifs. Ceux d'une initialisation en attente reçoivent aussi les
    ancrages (rien de sensible : des empreintes) ; ceux d'une initialisation contestée, non."""
    rows = db.execute(
        select(CapacityAssignment.bootstrap_run_id, PersonProfile.email)
        .join(User, User.id == CapacityAssignment.user_id)
        .join(PersonProfile, PersonProfile.user_id == User.id)
        .where(
            CapacityAssignment.capacity == Capacity.FOUNDER.value,
            CapacityAssignment.started_at <= at,
            (CapacityAssignment.ended_at.is_(None)) | (CapacityAssignment.ended_at > at),
            User.status == "active",
            PersonProfile.email.is_not(None),
        )
    ).all()
    contested = {
        run
        for run in {r for r, _ in rows if r is not None}
        if status_of(db, run) is RunStatus.CONTESTED
    }
    return sorted({email for run, email in rows if email and run not in contested})


def _alert(db: Session, sender: MailSender, at: datetime, problems: list[str]) -> None:
    for problem in problems:
        logger.error("Écart d'intégrité : %s", problem)
    recipients = founder_emails(db, at)
    if not recipients:
        logger.error("Alerte d'intégrité sans destinataire : aucun fondateur actif")
        return
    try:
        sender.send(
            tuple(recipients), NotificationAction(NotificationTitle.INTEGRITY_ALERT, ALERT_PATH)
        )
    except MailSendError:
        logger.exception("Alerte d'intégrité non envoyée")


def _broken(results: list[VerificationResult]) -> list[str]:
    return [
        f"chaîne {r.chain} cassée à l'entrée {r.first_bad_sequence} ({r.reason})"
        for r in results
        if not r.ok
    ]


def anchor(
    engine: Engine, store: AnchorStore, sender: MailSender, at: datetime, trigger: str
) -> AnchorOutcome | None:
    """Ancre la tête de chaque chaîne intègre. `at` précède la lecture des chaînes : une demande
    écrite avant `at` est couverte par cet ancrage."""
    with engine.connect() as connection:
        results = verify_all(connection)
    with Session(engine) as db:
        problems = _broken(results)
        if problems:
            _alert(db, sender, at, problems)
            return None
        if not results:
            logger.info("Aucune chaîne à ancrer")
            return None
        heads = tuple(Head(r.chain, r.count, r.head_hash) for r in results)
        run_id = uuid.uuid4()
        key = object_key(run_id, at)
        # D'abord hors du serveur : sans copie dans le bucket, pas d'ancrage enregistré.
        store.put(key, anchor_document(run_id, at, trigger, heads))
        for head in heads:
            db.add(
                IntegrityAnchor(
                    run_id=run_id,
                    chain=head.chain,
                    sequence=head.sequence,
                    head_hash=head.hash,
                    anchored_at=at,
                    trigger=trigger,
                    object_key=key,
                )
            )
        db.commit()
        sent = _mail_founders(db, sender, at, heads)
    logger.info("Ancrage %s écrit : %d chaîne(s), %d mail(s)", trigger, len(heads), sent)
    return AnchorOutcome(run_id, key, heads, sent)


def _mail_founders(db: Session, sender: MailSender, at: datetime, heads: tuple[Head, ...]) -> int:
    recipients = tuple(founder_emails(db, at))
    if not recipients:
        logger.warning("Ancrage sans mail : aucun fondateur actif")
        return 0
    sent = 0
    for head in heads:
        try:
            chain = ChainName[head.chain.upper()]
        except KeyError:
            logger.error("Chaîne sans nom de mail : %s", head.chain)
            continue
        try:
            sender.send(
                recipients,
                AnchorMail(
                    chain,
                    SequenceNumber(head.sequence),
                    Digest(head.hash.hex()),
                    UtcTimestamp(at.astimezone(UTC)),
                ),
            )
            sent += 1
        except MailSendError:
            logger.exception("Mail d'ancrage non envoyé (chaîne %s)", head.chain)
    return sent


def anchor_requested(db: Session) -> bool:
    """Une demande d'ancrage immédiat attend : écrite après le dernier ancrage."""
    last = db.scalar(select(func.max(IntegrityAnchor.anchored_at)))
    pending = select(AnchorRequest.id)
    if last is not None:
        pending = pending.where(AnchorRequest.requested_at > last)
    return bool(db.scalar(select(exists(pending))))


def anchor_if_requested(
    engine: Engine, store: AnchorStore, sender: MailSender, at: datetime
) -> AnchorOutcome | None:
    with Session(engine) as db:
        if not anchor_requested(db):
            return None
    return anchor(engine, store, sender, at, "immediate")


def verify_against_anchors(
    engine: Engine, store: AnchorStore, sender: MailSender, at: datetime
) -> list[str]:
    """Vérification quotidienne : chaînes intègres et identiques à chaque ancrage du bucket."""
    with engine.connect() as connection:
        problems = _broken(verify_all(connection))
    with Session(engine) as db:
        keys = store.keys()
        for key in keys:
            problems.extend(_compare(db, key, store.get(key)))
        known = set(keys)
        for missing in db.scalars(select(IntegrityAnchor.object_key).distinct()):
            if missing not in known:
                problems.append(f"ancrage {missing} absent du bucket")
        if problems:
            _alert(db, sender, at, problems)
        else:
            logger.info("Vérification d'intégrité : %d ancrage(s) concordant(s)", len(keys))
    return problems


def _compare(db: Session, key: str, body: bytes) -> list[str]:
    try:
        chains = json.loads(body)["chains"]
        anchored = [(str(c["chain"]), int(c["sequence"]), bytes.fromhex(c["hash"])) for c in chains]
    except (ValueError, KeyError, TypeError):
        return [f"ancrage {key} illisible"]
    problems = []
    for chain, sequence, digest in anchored:
        if sequence == 0:
            if digest != GENESIS:
                problems.append(f"ancrage {key} : chaîne {chain} vide mais empreinte non nulle")
            continue
        current = db.scalar(
            select(AuditEvent.hash).where(
                AuditEvent.chain == chain, AuditEvent.sequence == sequence
            )
        )
        if current is None:
            problems.append(f"chaîne {chain} : entrée ancrée n°{sequence} absente")
        elif current != digest:
            problems.append(f"chaîne {chain} : entrée n°{sequence} différente de l'ancrage")
    return problems


def main() -> int:
    """`python -m jini.integrity.anchoring` : ancrer maintenant (exploitation, essais)."""
    from sqlalchemy import create_engine

    from jini.config import get_settings
    from jini.integrity.storage import S3AnchorStore
    from jini.log_config import configure_logging
    from jini.mail import make_sender

    configure_logging()
    settings = get_settings()
    engine = create_engine(settings.app_database_url(), hide_parameters=True)
    try:
        outcome = anchor(
            engine, S3AnchorStore(settings), make_sender(settings), datetime.now(UTC), "immediate"
        )
    finally:
        engine.dispose()
    return 0 if outcome is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
