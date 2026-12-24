"""Vérification des chaînes du journal d'audit (D4, D11 : détection, pas prévention).

Recalcule chaque chaîne depuis la première entrée : numéros consécutifs depuis 1, empreinte
précédente égale à l'empreinte de l'entrée d'avant, empreinte de chaque entrée égale à celle de
sa forme canonique. Toute modification, suppression ou insertion directe en base se voit, sauf
une réécriture complète et cohérente de la chaîne : c'est ce que l'ancrage hors du serveur
(ticket #14) rend détectable.

Usage : `python -m jini.audit.verify` (code de sortie 1 si une chaîne est cassée).
"""

import logging
import sys
from dataclasses import dataclass

from sqlalchemy import Connection, create_engine, select
from sqlalchemy.orm import Session

from jini.audit.journal import hashed_fields
from jini.audit.models import AuditEvent
from jini.config import get_settings
from jini.integrity.hashing import GENESIS, entry_hash
from jini.log_config import configure_logging

logger = logging.getLogger("jini.integrity")


@dataclass(frozen=True)
class VerificationResult:
    chain: str
    ok: bool
    count: int
    head_hash: bytes
    first_bad_sequence: int | None = None
    reason: str | None = None


def verify_chain(connection: Connection, chain: str) -> VerificationResult:
    expected_previous = GENESIS
    count = 0
    with Session(bind=connection) as session:
        events = session.scalars(
            select(AuditEvent).where(AuditEvent.chain == chain).order_by(AuditEvent.sequence)
        )
        for event in events:
            count += 1
            reason = None
            if event.sequence != count:
                reason = "numéro manquant ou en trop"
            elif event.previous_hash != expected_previous:
                reason = "empreinte précédente différente"
            elif entry_hash(hashed_fields(event)) != event.hash:
                reason = "contenu modifié"
            if reason is not None:
                return VerificationResult(chain, False, count, expected_previous, count, reason)
            expected_previous = event.hash
    return VerificationResult(chain, True, count, expected_previous)


def verify_all(connection: Connection) -> list[VerificationResult]:
    chains = connection.execute(select(AuditEvent.chain).distinct()).scalars()
    return [verify_chain(connection, chain) for chain in sorted(chains)]


def main() -> int:
    configure_logging()
    engine = create_engine(get_settings().app_database_url(), hide_parameters=True)
    try:
        with engine.connect() as connection:
            results = verify_all(connection)
    finally:
        engine.dispose()
    broken = [r for r in results if not r.ok]
    for result in results:
        if result.ok:
            logger.info("Chaîne %s intègre : %d entrées", result.chain, result.count)
        else:
            logger.error(
                "Chaîne %s CASSÉE à l'entrée %s : %s",
                result.chain,
                result.first_bad_sequence,
                result.reason,
            )
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
