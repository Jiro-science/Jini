"""Conservation des données techniques (ADR-0010, SPEC §11.3).

Deux étapes, chacune avec le rôle le plus restreint possible :
1. `end_expired_sessions` (rôle applicatif, UPDATE) : une session expirée que personne n'a
   rouverte est marquée « terminée », à l'instant où elle a réellement expiré, et perd son ID
   token ; une demande de connexion abandonnée perd son nonce et son vérificateur PKCE ;
2. `purge` (rôle de purge, SELECT et DELETE sur les seules tables techniques) : supprime ce qui
   a dépassé la durée de conservation (12 mois par défaut, réglage).

Lancement : `python -m jini.retention` (planifié par le worker quand il existera). La trace de
chaque passage dans le journal d'audit chaîné viendra avec ce journal (ticket #13) ; d'ici là,
le bilan est écrit dans le journal technique.
"""

import logging
from datetime import datetime

from sqlalchemy import Engine, text

from jini.config import Settings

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
    }
    with purge_engine.begin() as connection:
        sessions = connection.execute(PURGE_SESSIONS, parameters).rowcount
        login_requests = connection.execute(PURGE_LOGIN_REQUESTS, parameters).rowcount
    summary = {"sessions": sessions, "login_requests": login_requests}
    logger.info(
        "Purge des données techniques : %d sessions, %d demandes de connexion",
        sessions,
        login_requests,
    )
    return summary
