"""Écriture dans le journal d'audit chaîné (SPEC §4.3, ticket #13).

Chaque entrée porte : qui (UUID), quoi (code d'action), quand, sur quelle ressource (type et
UUID), état avant et après, pourquoi. Elle est chaînée à la précédente de sa chaîne par
l'empreinte SHA-256 de sa forme canonique.

- **Sérialisation par chaîne** : un verrou PostgreSQL de transaction (`pg_advisory_xact_lock`)
  par chaîne ; deux écritures simultanées ne peuvent pas produire deux suites du même maillon.
- **Que des identifiants (D48)** : « avant » et « après » n'acceptent que des clés en
  snake_case et des valeurs scalaires sûres (UUID, nombre, booléen, date, code en minuscules) ;
  un nom, une adresse mail, un RIB ou tout texte libre est refusé avant l'écriture. Seul le
  « pourquoi » est un texte libre (D48 : rappel affiché de ne pas y mettre de donnée
  personnelle).
- L'adresse IP et l'appareil vont dans `audit_event_contexts`, hors de la chaîne (ADR-0010).
"""

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from jini.audit.models import AuditEvent, AuditEventContext
from jini.integrity.hashing import GENESIS, entry_hash

DEFAULT_CHAIN = "audit"
MAX_RATIONALE = 500
_CODE = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,63}$")
_KEY = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_CHAIN = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")


class Category(StrEnum):
    BUSINESS = "business"
    SECURITY = "security"


@dataclass(frozen=True)
class Context:
    """Adresse IP et appareil : hors de la chaîne, purgeables (ADR-0010)."""

    ip_address: str | None
    user_agent: str | None


def _safe_value(key: str, value: Any) -> Any:
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError(f"Audit : date sans fuseau pour « {key} »")
        return value.astimezone(UTC).isoformat(timespec="microseconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str) and _CODE.fullmatch(value):
        return value
    raise ValueError(f"Audit : valeur refusée pour « {key} » (identifiant ou code seulement)")


def _safe_state(state: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if state is None:
        return None
    safe = {}
    for key, value in state.items():
        if not isinstance(key, str) or not _KEY.fullmatch(key):
            raise ValueError("Audit : clé refusée (snake_case seulement)")
        safe[key] = _safe_value(key, value)
    return safe


def hashed_fields(event: AuditEvent) -> dict[str, Any]:
    """Champs couverts par l'empreinte, sous leur forme canonique (écriture et vérification)."""
    return {
        "chain": event.chain,
        "sequence": event.sequence,
        "previous_hash": event.previous_hash.hex(),
        "occurred_at": event.occurred_at.astimezone(UTC).isoformat(timespec="microseconds"),
        "category": event.category,
        "action": event.action,
        "actor_id": str(event.actor_id) if event.actor_id else None,
        "resource_type": event.resource_type,
        "resource_id": str(event.resource_id) if event.resource_id else None,
        "before": event.before,
        "after": event.after,
        "rationale": event.rationale,
    }


def record_event(
    db: Session,
    *,
    category: Category,
    action: str,
    actor_id: uuid.UUID | None,
    resource_type: str,
    resource_id: uuid.UUID | None,
    occurred_at: datetime,
    before: Mapping[str, Any] | None = None,
    after: Mapping[str, Any] | None = None,
    rationale: str | None = None,
    context: Context | None = None,
    chain: str = DEFAULT_CHAIN,
) -> AuditEvent:
    """Ajoute une entrée à la chaîne, dans la transaction de l'appelant."""
    if not _CHAIN.fullmatch(chain):
        raise ValueError("Audit : nom de chaîne refusé")
    for name, code in (("action", action), ("resource_type", resource_type)):
        if not _CODE.fullmatch(code):
            raise ValueError(f"Audit : {name} doit être un code (minuscules, sans espace)")
    if rationale is not None and len(rationale) > MAX_RATIONALE:
        raise ValueError("Audit : pourquoi trop long")
    if occurred_at.tzinfo is None:
        raise ValueError("Audit : date sans fuseau")
    safe_before, safe_after = _safe_state(before), _safe_state(after)

    # Un seul écrivain à la fois par chaîne, jusqu'à la fin de la transaction.
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"jini.audit.{chain}"},
    )
    last = db.execute(
        select(AuditEvent.sequence, AuditEvent.hash)
        .where(AuditEvent.chain == chain)
        .order_by(AuditEvent.sequence.desc())
        .limit(1)
    ).one_or_none()
    event = AuditEvent(
        chain=chain,
        sequence=(last.sequence + 1) if last else 1,
        occurred_at=occurred_at.astimezone(UTC),
        category=str(category),
        action=action,
        actor_id=actor_id,
        resource_type=resource_type,
        resource_id=resource_id,
        before=safe_before,
        after=safe_after,
        rationale=rationale,
        previous_hash=last.hash if last else GENESIS,
    )
    event.hash = entry_hash(hashed_fields(event))
    db.add(event)
    db.flush()
    if context is not None:
        db.add(
            AuditEventContext(
                event_id=event.id,
                ip_address=context.ip_address,
                user_agent=(context.user_agent or "")[:255] or None,
                created_at=occurred_at,
            )
        )
    return event
