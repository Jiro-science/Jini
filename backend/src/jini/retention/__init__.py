"""Conservation des données techniques (ADR-0010, SPEC §11.3).

Deux étapes, chacune avec le rôle le plus restreint possible :
1. `end_expired_sessions` (rôle applicatif, UPDATE) : une session expirée que personne n'a
   rouverte est marquée « terminée », à l'instant où elle a réellement expiré, et perd son ID
   token ; une demande de connexion abandonnée perd son nonce et son vérificateur PKCE ;
2. `purge` (rôle de purge, SELECT et DELETE sur les seules tables techniques) : supprime ce qui
   a dépassé la durée de conservation (12 mois par défaut, réglage), y compris les adresses IP et
   appareils de l'audit, gardés hors de la chaîne ; la chaîne elle-même reste intouchable.

`run_retention` enchaîne les deux et inscrit le bilan au journal d'audit chaîné (uniquement des
nombres, D48). Lancement : chaque jour par le worker (`python -m jini.worker`, #49), ou à la
main avec `python -m jini.retention`.
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.config import Settings
from jini.policies.messaging import ERASED_AFTER

logger = logging.getLogger("jini.retention")

# Instant réel d'expiration d'une session : fin de la durée maximale ou de l'inactivité tolérée,
# soit LEAST(expires_at, last_seen_at + inactivité). Requêtes écrites en entier, valeurs liées.
END_EXPIRED_SESSIONS = text(
    "UPDATE jini.sessions "
    "SET ended_at = LEAST(expires_at, last_seen_at + make_interval(mins => :idle)), "
    "end_reason = 'expired', id_token = NULL "
    "WHERE ended_at IS NULL "
    "AND LEAST(expires_at, last_seen_at + make_interval(mins => :idle)) <= :now"
)
FORGET_ABANDONED_REQUESTS = text(
    "UPDATE jini.login_requests SET nonce = NULL, code_verifier = NULL "
    "WHERE expires_at <= :now AND (nonce IS NOT NULL OR code_verifier IS NOT NULL)"
)
PURGE_SESSIONS = text(
    "DELETE FROM jini.sessions WHERE COALESCE(ended_at, "
    "LEAST(expires_at, last_seen_at + make_interval(mins => :idle))) "
    "< :now - make_interval(months => :months)"
)
PURGE_LOGIN_REQUESTS = text(
    "DELETE FROM jini.login_requests WHERE expires_at < :now - make_interval(months => :months)"
)
# Liens de téléchargement (#21) : valables quelques secondes ; gardés comme les demandes de
# connexion, puis supprimés (le téléchargement lui-même reste au journal d'audit).
PURGE_FILE_LINKS = text(
    "DELETE FROM jini.file_links WHERE expires_at < :now - make_interval(months => :months)"
)
PURGE_AUDIT_CONTEXTS = text(
    "DELETE FROM jini.audit_event_contexts "
    "WHERE created_at < :now - make_interval(months => :ip_months)"
)
# Messagerie (ADR-0053) : seule exception à « rien ne s'efface ». La ligne reste, vidée de son
# contenu : message supprimé depuis 30 jours, texte remplacé par une correction depuis 30 jours,
# fichier d'un message effacé ou jamais envoyé. Un message transmis avec un signalement ouvert
# attend la fin du traitement.
ERASE_MESSAGES = text(
    "UPDATE jini.messages SET body = NULL, card_kind = NULL, card_id = NULL, erased_at = :now "
    "WHERE erased_at IS NULL AND deleted_at < :erased_before AND NOT EXISTS ("
    "SELECT 1 FROM jini.message_report_items i JOIN jini.message_reports r ON r.id = i.report_id "
    "WHERE i.message_id = messages.id AND r.closed_at IS NULL)"
)
ERASE_VERSIONS = text(
    "UPDATE jini.message_versions v SET body = NULL, erased_at = :now "
    "WHERE erased_at IS NULL AND (replaced_at < :erased_before OR EXISTS ("
    "SELECT 1 FROM jini.messages m WHERE m.id = v.message_id AND m.erased_at IS NOT NULL)) "
    "AND NOT EXISTS ("
    "SELECT 1 FROM jini.message_report_items i JOIN jini.message_reports r ON r.id = i.report_id "
    "WHERE i.message_id = v.message_id AND r.closed_at IS NULL)"
)
# Oublier la clé d'un fichier le rend illisible, dans le bucket comme dans ses copies.
ERASE_ATTACHMENTS = text(
    "UPDATE jini.message_attachments SET file_key = NULL, name = NULL, erased_at = :now "
    "WHERE erased_at IS NULL AND ((message_id IS NULL AND uploaded_at < :unsent_before) "
    "OR EXISTS (SELECT 1 FROM jini.messages m WHERE m.id = message_id "
    "AND m.erased_at IS NOT NULL))"
)
ERASE_POLL_OPTIONS = text(
    "UPDATE jini.message_poll_options o SET label = NULL WHERE label IS NOT NULL AND EXISTS ("
    "SELECT 1 FROM jini.messages m WHERE m.id = o.message_id AND m.erased_at IS NOT NULL)"
)
ERASE_STATUSES = text(
    "UPDATE jini.messaging_preferences SET status = NULL, status_until = NULL "
    "WHERE status_until <= :now"
)
# Envoi prévu resté sans décision (trop en retard, ou droit perdu) : effacé après 30 jours.
ERASE_SCHEDULED = text(
    "UPDATE jini.scheduled_messages SET body = NULL, state = 'cancelled' "
    "WHERE state IN ('late', 'refused') AND settled_at < :erased_before"
)
UNSENT_ATTACHMENT_KEPT = timedelta(days=1)


def end_expired_sessions(app_engine: Engine, settings: Settings, now: datetime) -> int:
    with app_engine.begin() as connection:
        result = connection.execute(
            END_EXPIRED_SESSIONS,
            {"idle": settings.session_idle_minutes, "now": now},
        )
        connection.execute(FORGET_ABANDONED_REQUESTS, {"now": now})
    return result.rowcount


def purge(purge_engine: Engine, settings: Settings, now: datetime) -> dict[str, int]:
    parameters = {
        "idle": settings.session_idle_minutes,
        "now": now,
        "months": settings.session_retention_months,
        "ip_months": settings.ip_retention_months,
    }
    erasure = {
        "now": now,
        "erased_before": now - ERASED_AFTER,
        "unsent_before": now - UNSENT_ATTACHMENT_KEPT,
    }
    with purge_engine.begin() as connection:
        sessions = connection.execute(PURGE_SESSIONS, parameters).rowcount
        login_requests = connection.execute(PURGE_LOGIN_REQUESTS, parameters).rowcount
        audit_contexts = connection.execute(PURGE_AUDIT_CONTEXTS, parameters).rowcount
        file_links = connection.execute(PURGE_FILE_LINKS, parameters).rowcount
        messages = connection.execute(ERASE_MESSAGES, erasure).rowcount
        versions = connection.execute(ERASE_VERSIONS, erasure).rowcount
        attachments = connection.execute(ERASE_ATTACHMENTS, erasure).rowcount
        connection.execute(ERASE_POLL_OPTIONS)
        scheduled = connection.execute(ERASE_SCHEDULED, erasure).rowcount
        statuses = connection.execute(ERASE_STATUSES, erasure).rowcount
    summary = {
        "sessions": sessions,
        "login_requests": login_requests,
        "audit_contexts": audit_contexts,
        "file_links": file_links,
        "messages": messages,
        "message_versions": versions,
        "message_attachments": attachments,
        "message_statuses": statuses,
        "scheduled_messages": scheduled,
    }
    logger.info(
        "Purge des données techniques : %d sessions, %d demandes de connexion, "
        "%d contextes d'audit, %d liens de fichiers",
        sessions,
        login_requests,
        audit_contexts,
        file_links,
    )
    return summary


def run_retention(
    app_engine: Engine, purge_engine: Engine, settings: Settings, now: datetime
) -> dict[str, int]:
    """Un passage complet, puis sa trace dans le journal d'audit chaîné."""
    ended = end_expired_sessions(app_engine, settings, now)
    purged = purge(purge_engine, settings, now)
    summary = {
        "sessions_ended": ended,
        "sessions_deleted": purged["sessions"],
        "login_requests_deleted": purged["login_requests"],
        "audit_contexts_deleted": purged["audit_contexts"],
        "file_links_deleted": purged["file_links"],
        "messages_erased": purged["messages"],
        "message_versions_erased": purged["message_versions"],
        "message_attachments_erased": purged["message_attachments"],
        "message_statuses_erased": purged["message_statuses"],
        "scheduled_messages_erased": purged["scheduled_messages"],
    }
    with Session(app_engine) as db, db.begin():
        record_event(
            db,
            category=Category.SECURITY,
            action="retention.completed",
            actor_id=None,
            resource_type="retention",
            resource_id=None,
            occurred_at=now,
            after=summary,
        )
    return summary
