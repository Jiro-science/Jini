"""Contrôle d'intégrité d'une base, par exemple restaurée d'une sauvegarde (#25, ADR-0027).

`python -m jini.integrity.check` (base désignée par `JINI_DB_NAME`) : recalcule les chaînes, puis
compare chaque ancrage du bucket verrouillé à l'entrée de même numéro. Aucun mail n'est envoyé.

Différence avec la vérification quotidienne : un ancrage **postérieur** à l'état restauré (numéro
au-delà de la dernière entrée) n'est pas une falsification, mais la perte des données écrites
après la sauvegarde. Il est compté à part. Une empreinte différente reste un écart.
Code de sortie : 0 si aucun écart, 1 sinon.
"""

import json
import sys
from dataclasses import dataclass, field

from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session

from jini.audit.models import AuditEvent
from jini.audit.verify import verify_all
from jini.config import get_settings
from jini.integrity.storage import AnchorStore, S3AnchorStore


@dataclass
class CheckReport:
    chains: dict[str, int] = field(default_factory=dict)
    anchors: int = 0
    # Entrées ancrées après l'état contrôlé (perte de données depuis la sauvegarde).
    newer: int = 0
    problems: list[str] = field(default_factory=list)


def check(engine: Engine, store: AnchorStore) -> CheckReport:
    report = CheckReport()
    with engine.connect() as connection:
        for result in verify_all(connection):
            report.chains[result.chain] = result.count
            if not result.ok:
                report.problems.append(
                    f"chaîne {result.chain} cassée à l'entrée {result.first_bad_sequence}"
                )
    stored = store.keys()
    with Session(engine) as db:
        for key in stored:
            report.anchors += 1
            try:
                chains = json.loads(store.get(key))["chains"]
            except (ValueError, KeyError, TypeError):
                report.problems.append(f"ancrage {key} illisible")
                continue
            for item in chains:
                chain, sequence = str(item["chain"]), int(item["sequence"])
                if sequence == 0:
                    continue
                if sequence > report.chains.get(chain, 0):
                    report.newer += 1
                    continue
                current = db.scalar(
                    select(AuditEvent.hash).where(
                        AuditEvent.chain == chain, AuditEvent.sequence == sequence
                    )
                )
                if current is None or current.hex() != item["hash"]:
                    report.problems.append(f"chaîne {chain} : n°{sequence} différente de l'ancrage")
    return report


def main() -> int:
    settings = get_settings()
    engine = create_engine(settings.app_database_url(), hide_parameters=True)
    try:
        report = check(engine, S3AnchorStore(settings))
    finally:
        engine.dispose()
    print(
        json.dumps(
            {
                "database": settings.db_name,
                "chains": report.chains,
                "anchors": report.anchors,
                "anchored_after_this_state": report.newer,
                "problems": report.problems,
            },
            ensure_ascii=False,
        )
    )
    return 1 if report.problems else 0


if __name__ == "__main__":
    sys.exit(main())
