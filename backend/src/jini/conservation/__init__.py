"""Conservation des données techniques (ADR-0010, SPEC §11.3).

Deux étapes, chacune avec le rôle le plus restreint possible :
1. `terminer_sessions_expirees` (rôle applicatif, UPDATE) : une session expirée que personne n'a
   rouverte est marquée « terminée », à l'instant où elle a réellement expiré, et perd son ID
   token ; une demande de connexion abandonnée perd son nonce et son vérificateur PKCE ;
2. `purger` (rôle de purge, SELECT et DELETE sur les seules tables techniques) : supprime ce qui
   a dépassé la durée de conservation (12 mois par défaut, réglage).

Lancement : `python -m jini.conservation` (planifié par le worker quand il existera). La trace de
chaque passage dans le journal d'audit chaîné viendra avec ce journal (ticket #13) ; d'ici là,
le bilan est écrit dans le journal technique.
"""

import logging
from datetime import datetime

from sqlalchemy import Engine, text

from jini.config import Settings

journal = logging.getLogger("jini.conservation")

# Instant réel d'expiration d'une session : fin de la durée maximale ou de l'inactivité tolérée,
# soit LEAST(expires_at, last_seen_at + inactivité). Requêtes écrites en entier, valeurs liées.
TERMINER_EXPIREES = text(
    "UPDATE jini.sessions "
    "SET ended_at = LEAST(expires_at, last_seen_at + make_interval(mins => :inactivite)), "
    "end_reason = 'expired', id_token = NULL "
    "WHERE ended_at IS NULL "
    "AND LEAST(expires_at, last_seen_at + make_interval(mins => :inactivite)) <= :maintenant"
)
OUBLIER_DEMANDES_ABANDONNEES = text(
    "UPDATE jini.login_requests SET nonce = NULL, code_verifier = NULL "
    "WHERE expires_at <= :maintenant AND (nonce IS NOT NULL OR code_verifier IS NOT NULL)"
)
PURGER_SESSIONS = text(
    "DELETE FROM jini.sessions WHERE COALESCE(ended_at, "
    "LEAST(expires_at, last_seen_at + make_interval(mins => :inactivite))) "
    "< :maintenant - make_interval(months => :mois)"
)
PURGER_DEMANDES = text(
    "DELETE FROM jini.login_requests "
    "WHERE expires_at < :maintenant - make_interval(months => :mois)"
)


def terminer_sessions_expirees(moteur_app: Engine, settings: Settings, maintenant: datetime) -> int:
    with moteur_app.begin() as connexion:
        resultat = connexion.execute(
            TERMINER_EXPIREES,
            {"inactivite": settings.session_inactivite_minutes, "maintenant": maintenant},
        )
        connexion.execute(OUBLIER_DEMANDES_ABANDONNEES, {"maintenant": maintenant})
    return resultat.rowcount


def purger(moteur_purge: Engine, settings: Settings, maintenant: datetime) -> dict[str, int]:
    parametres = {
        "inactivite": settings.session_inactivite_minutes,
        "maintenant": maintenant,
        "mois": settings.session_conservation_mois,
    }
    with moteur_purge.begin() as connexion:
        sessions = connexion.execute(PURGER_SESSIONS, parametres).rowcount
        demandes = connexion.execute(PURGER_DEMANDES, parametres).rowcount
    bilan = {"sessions": sessions, "login_requests": demandes}
    journal.info(
        "Purge des données techniques : %d sessions, %d demandes de connexion", sessions, demandes
    )
    return bilan
