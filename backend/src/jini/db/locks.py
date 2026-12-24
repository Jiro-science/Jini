"""Verrou d'une ressource, jusqu'à la fin de la transaction.

Consultatif : beaucoup de tables sont en ajout seul, donc sans droit de `SELECT FOR UPDATE`. À
prendre **avant** de lire ce qu'on contrôle : deux gestes simultanés se suivent, et le second voit
ce que le premier a écrit."""

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session


def one_at_a_time(db: Session, kind: str, resource_id: uuid.UUID) -> None:
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.{kind}.{resource_id}"},
    )
