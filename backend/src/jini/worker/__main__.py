"""Worker : `python -m jini.worker` (service Compose `worker`)."""

import logging
import signal
import threading
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from jini.budgets.service import alert_budgets
from jini.capital.circuit import make_effective as circuit_effective
from jini.capital.service import make_effective, remind_unverified
from jini.commitments.service import ask_still_useful, generate_expenses
from jini.company_settings.service import tuned_from
from jini.config import Settings, get_settings
from jini.dividends.service import CIRCUIT as DIVIDENDS
from jini.expense_requests.service import follow_up as follow_up_requests
from jini.expenses.service import remind_missing_receipts
from jini.integrity.anchoring import anchor, anchor_if_requested, verify_against_anchors
from jini.integrity.storage import AnchorStore, S3AnchorStore, StorageNotConfiguredError
from jini.log_config import configure_logging
from jini.mail import make_sender
from jini.messaging import later, ownership
from jini.monthly.service import announce
from jini.policies.capital import ObjectionPeriod
from jini.reports.followup import follow_up_reports
from jini.retention import run_retention
from jini.signatures.jobs import follow_up as signature_follow_up
from jini.statutes.service import CIRCUIT as STATUTES
from jini.statutes.service import objection_terms
from jini.vault.readings import follow_up_readings
from jini.vault.service import alert_expiries
from jini.worker import Job, daily, next_hour, next_minute, run_schedule

logger = logging.getLogger("jini.worker")

# Marqueur lu par le contrôle de santé du conteneur : tmpfs propre au worker, réservé à son
# utilisateur (compose.yaml).
READY_FILE = Path("/run/jini-worker/ready")


def main() -> None:
    configure_logging()
    settings = get_settings()
    app_engine = create_engine(
        settings.app_database_url(), pool_pre_ping=True, hide_parameters=True
    )
    purge_engine = create_engine(
        settings.purge_database_url(), pool_pre_ping=True, hide_parameters=True
    )
    stop = threading.Event()

    # Arrêt propre sur SIGTERM (docker stop) : l'attente en cours est interrompue.
    def request_stop(_signum: int, _frame: FrameType | None) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    # Prêt seulement si la base répond aux deux rôles : une erreur de configuration se voit
    # au démarrage, pas à 2 h du matin.
    for engine in (app_engine, purge_engine):
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    READY_FILE.touch()

    def retention(_slot: datetime) -> None:
        run_retention(app_engine, purge_engine, settings, datetime.now(UTC))

    def period() -> ObjectionPeriod:
        # Délai statutaire s'il est en vigueur, lu à chaque passage (§5.2, ADR-0037).
        with Session(app_engine) as db:
            return objection_terms(db, settings)

    def tuned() -> Settings:
        # Réglages courants saisis dans Jini (§7.2), lus à chaque passage.
        return tuned_from(app_engine, settings)

    jobs = [
        Job("retention", retention, daily(settings.retention_hour_utc)),
        # Mouvements de capital : effectifs à la fin du délai d'opposition (RG-05), ancrés.
        Job(
            "capital_effects",
            lambda _slot: make_effective(app_engine, datetime.now(UTC), period()),
            next_hour,
        ),
        # Paramètres statutaires (§5.5) et dividendes : même circuit, même délai.
        Job(
            "statutes_and_dividends_effects",
            lambda _slot: (
                circuit_effective(app_engine, STATUTES, datetime.now(UTC), period()),
                circuit_effective(app_engine, DIVIDENDS, datetime.now(UTC), period()),
            ),
            next_hour,
        ),
    ]
    # Messagerie (#195) : envois prévus et rappels, à la minute.
    settings.require_message_keys()
    jobs.append(
        Job(
            "messaging_later",
            lambda _slot: later.run(app_engine, settings, datetime.now(UTC)),
            next_minute,
        )
    )
    # Équipe ou canal privé sans propriétaire : fonction terminée, compte bloqué (#209).
    jobs.append(
        Job(
            "messaging_owners",
            lambda _slot: ownership.settle_all(app_engine, datetime.now(UTC)),
            next_minute,
        )
    )
    settings.require_anchor_storage()
    try:
        store: AnchorStore = S3AnchorStore(settings)
    except StorageNotConfiguredError:
        # Sans bucket, pas d'ancrage : seulement en local (refusé sur un serveur juste avant).
        logger.warning("Ancrage désactivé : bucket non configuré (JINI_ANCHOR_S3_*)")
    else:
        sender = make_sender(settings)
        jobs += [
            # Relance du lundi (7 h UTC) : lignes du capital non vérifiées (D20).
            Job(
                "capital_reminders",
                lambda _slot: remind_unverified(app_engine, sender, datetime.now(UTC)),
                daily(7),
            ),
            # Justificatifs manquants (ADR-0031) : chaque jour à 7 h UTC (8 h à Libreville).
            Job(
                "expense_receipts",
                lambda _slot: remind_missing_receipts(
                    app_engine,
                    sender,
                    datetime.now(UTC),
                    author_days=tuned().expense_receipt_author_days,
                    validator_days=tuned().expense_receipt_validator_days,
                    limit=tuned().expense_double_validation_xaf,
                ),
                daily(7),
            ),
            # Demandes de dépense (ADR-0066) : expiration, avances pas encore versées, à 7 h UTC.
            Job(
                "expense_requests",
                lambda _slot: follow_up_requests(app_engine, sender, datetime.now(UTC), tuned()),
                daily(7),
            ),
            # Engagements récurrents (§6.D) : dépenses des échéances proches, puis « Toujours
            # utile ? » avant la date limite de résiliation, à 6 h UTC.
            Job(
                "commitments",
                lambda _slot: (
                    generate_expenses(
                        app_engine,
                        sender,
                        datetime.now(UTC),
                        lead_days=tuned().commitment_lead_days,
                        settings=tuned(),
                    ),
                    ask_still_useful(app_engine, sender, datetime.now(UTC)),
                ),
                daily(6),
            ),
            # Budgets mensuels (§6.C) : alerte à 80 % puis au dépassement, chaque heure.
            Job(
                "budget_alerts",
                lambda _slot: alert_budgets(app_engine, sender, datetime.now(UTC), tuned()),
                next_hour,
            ),
            # Signalements sans réponse (ADR-0032) : rappel, puis remontée, à 7 h UTC.
            Job(
                "report_followup",
                lambda _slot: follow_up_reports(
                    app_engine,
                    sender,
                    datetime.now(UTC),
                    reminder_days=tuned().report_reminder_days,
                    escalation_days=tuned().report_escalation_days,
                ),
                daily(7),
            ),
            # Rapport mensuel (§6.C) : avis le 1er du mois à 7 h UTC, une seule fois.
            Job(
                "monthly_report",
                lambda _slot: announce(app_engine, sender, datetime.now(UTC)),
                daily(7),
            ),
            # Coffre-fort (§6.F) : échéances, à 7 h UTC, un avis par document et par type.
            Job(
                "vault_expiries",
                lambda _slot: alert_expiries(
                    app_engine, sender, datetime.now(UTC), tuned().vault_expiry_alert_days
                ),
                daily(7),
            ),
            # Lectures demandées (#169) : relance 2 jours avant l'échéance, puis le demandeur.
            Job(
                "vault_readings",
                lambda _slot: follow_up_readings(app_engine, sender, datetime.now(UTC)),
                daily(7),
            ),
            # Signature (§6.H) : relances, expiration, reprise du scellement, chaque heure.
            Job(
                "signature_follow_up",
                lambda _slot: signature_follow_up(
                    app_engine,
                    tuned(),
                    sender,
                    datetime.now(UTC),
                    tuned().signature_reminder_days,
                ),
                next_hour,
            ),
            Job(
                "anchoring",
                lambda _slot: anchor(app_engine, store, sender, datetime.now(UTC), "daily"),
                daily(settings.anchoring_hour_utc),
            ),
            Job(
                "verification",
                lambda _slot: verify_against_anchors(app_engine, store, sender, datetime.now(UTC)),
                daily(settings.verification_hour_utc),
            ),
            Job(
                "immediate_anchoring",
                lambda _slot: anchor_if_requested(app_engine, store, sender, datetime.now(UTC)),
                next_minute,
            ),
        ]

    logger.info("Worker démarré : %s", ", ".join(job.name for job in jobs))
    try:
        run_schedule(
            jobs,
            clock=lambda: datetime.now(UTC),
            sleep=lambda seconds: stop.wait(max(seconds, 0)),
            should_stop=stop.is_set,
        )
    finally:
        app_engine.dispose()
        purge_engine.dispose()
        logger.info("Worker arrêté")


if __name__ == "__main__":
    main()
