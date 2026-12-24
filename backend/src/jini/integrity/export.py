"""Export des chaînes pour la vérification hors du serveur (ADR-0025).

`python -m jini.integrity.export > chaines.jsonl` : une ligne JSON par entrée, chaîne par chaîne
et dans l'ordre, {"fields": <forme canonique de l'entrée>, "hash": "<hex>"}. À faire de
préférence sur une sauvegarde restaurée (#25) ; le fichier se vérifie ensuite sur le poste d'un
fondateur avec `jini/integrity/offline.py`.

Le contenu est celui de la chaîne : des identifiants et des codes (D48), et les « pourquoi ».
"""

import json
import sys
from collections.abc import Iterator
from typing import TextIO

from sqlalchemy import Connection, create_engine, select
from sqlalchemy.orm import Session

from jini.audit.journal import hashed_fields
from jini.audit.models import AuditEvent
from jini.config import get_settings


def export_lines(connection: Connection) -> Iterator[str]:
    with Session(bind=connection) as session:
        events = session.scalars(select(AuditEvent).order_by(AuditEvent.chain, AuditEvent.sequence))
        for event in events:
            yield json.dumps(
                {"fields": hashed_fields(event), "hash": event.hash.hex()}, ensure_ascii=False
            )


def write_export(connection: Connection, out: TextIO) -> int:
    count = 0
    for line in export_lines(connection):
        out.write(line + "\n")
        count += 1
    return count


def main() -> int:
    engine = create_engine(get_settings().app_database_url(), hide_parameters=True)
    try:
        with engine.connect() as connection:
            count = write_export(connection, sys.stdout)
    finally:
        engine.dispose()
    print(f"{count} entrée(s) exportée(s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
