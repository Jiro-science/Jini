"""Remise à zéro de la base de la démo Render (ADR-0051), une fois par jeton.

`start-render.sh` la lance avant les migrations quand `JINI_DEMO_RESET` porte un jeton :
1. `python -m jini.demo.reset check` : code 0 si la remise à zéro doit avoir lieu ; refus en
   production, hors d'une base « demo », sans secret du migrateur, ou si ce jeton a déjà servi ;
2. `python -m jini.demo.reset empty` : toutes les tables sont vidées, mêmes garde-fous que `check`.
   Annuler une migration remet d'anciennes contraintes, que des lignes récentes ne respectent pas ;
3. `alembic downgrade base` puis `alembic upgrade head` (rôle des migrations) : toutes les
   tables de Jini sont supprimées puis recréées vides ;
4. `python -m jini.demo.reset mark` : trace `demo.reset` avec l'empreinte du jeton, pour qu'un
   redémarrage de l'instance n'efface pas une seconde fois.

Les comptes Zitadel ne sont pas touchés : l'import des comptes les retrouve par identifiant.
"""

import hashlib
import logging
import sys
from datetime import UTC, datetime

from sqlalchemy import Connection, create_engine, inspect, select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

import jini.db.models  # noqa: F401 (tous les modèles, pour les clés étrangères)
from jini.audit.journal import Category, record_event
from jini.audit.models import AuditEvent
from jini.config import Settings
from jini.log_config import configure_logging

logger = logging.getLogger("jini.demo_reset")


class ResetSettings(Settings):
    demo_reset: str = ""


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def refusal(settings: ResetSettings) -> str | None:
    if settings.environment == "production":
        return "refusé en production"
    if "demo" not in settings.db_name.lower():
        return "la base ne porte pas « demo » dans son nom"
    if len(settings.demo_reset) < 8:
        return "JINI_DEMO_RESET absent ou trop court (8 caractères minimum)"
    if settings.db_migrator_password is None:
        return "secret du migrateur absent"
    return None


def already_done(settings: ResetSettings) -> bool:
    engine = create_engine(settings.migrator_database_url(), hide_parameters=True)
    try:
        with Session(engine) as db:
            events = db.scalars(select(AuditEvent.after).where(AuditEvent.action == "demo.reset"))
            digest = token_digest(settings.demo_reset)
            return any((after or {}).get("token_sha256") == digest for after in events)
    except ProgrammingError:
        return False  # base sans tables : rien à protéger
    finally:
        engine.dispose()


def empty(connection: Connection) -> None:
    """Vide toutes les tables de Jini, sauf le numéro de migration."""
    quote = connection.dialect.identifier_preparer.quote
    tables = [
        f"jini.{quote(name)}"
        for name in inspect(connection).get_table_names(schema="jini")
        if name != "alembic_version"
    ]
    if tables:
        connection.execute(text(f"TRUNCATE {', '.join(tables)}"))


def mark(settings: ResetSettings) -> None:
    engine = create_engine(settings.migrator_database_url(), hide_parameters=True)
    try:
        with Session(engine) as db, db.begin():
            record_event(
                db,
                category=Category.SECURITY,
                action="demo.reset",
                actor_id=None,
                resource_type="demo_fixture",
                resource_id=None,
                occurred_at=datetime.now(UTC),
                after={"token_sha256": token_digest(settings.demo_reset)},
                rationale="Démo Render : base remise à zéro à la demande du porteur (ADR-0051)",
            )
    finally:
        engine.dispose()


def main(argv: list[str]) -> int:
    configure_logging()
    settings = ResetSettings()
    if argv[:1] == ["mark"]:
        mark(settings)
        logger.info("Démo : remise à zéro tracée")
        return 0
    reason = refusal(settings)
    if reason is not None:
        logger.info("Démo : pas de remise à zéro (%s)", reason)
        return 1
    if already_done(settings):
        logger.info("Démo : remise à zéro déjà faite pour ce jeton")
        return 1
    if argv[:1] == ["empty"]:
        engine = create_engine(settings.migrator_database_url(), hide_parameters=True)
        try:
            with engine.begin() as connection:
                empty(connection)
        finally:
            engine.dispose()
        logger.warning("Démo : tables vidées")
        return 0
    logger.warning("Démo : remise à zéro de la base")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
