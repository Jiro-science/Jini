"""Compte de démonstration, en local et en CI uniquement (jamais sur un serveur).

Crée deux utilisateurs dans Zitadel (mot de passe donné par JINI_DEMO_PASSWORD) et leurs comptes
Jini reliés par `idp_subject` :
- « demo », pour se connecter à la main en développement ;
- « e2e », réservé aux tests Playwright : les facteurs qu'une personne enregistre sur « demo »
  (une clé de sécurité, par exemple) ne gênent jamais les tests, et les tests ne déclenchent
  jamais l'authentificateur de la machine ;
- « e2e-passkey », réservé aux tests Playwright de la passkey (authentificateur virtuel du
  navigateur de test, ticket #15).
Les vrais comptes naîtront de l'initialisation (#16) et de l'inscription (#19). Le second facteur
est enregistré par la personne à sa première connexion.

Usage : `python -m jini.identity.demo_account` (service `demo-account`, profil Compose « demo »).
Option `--founder` : donne aussi la qualité de fondateur au compte « demo », pour voir Jini comme
un fondateur en local. Rôle sensible : Jini exige alors une passkey avant d'ouvrir ses droits.
"""

import logging
import sys

from pydantic import SecretStr
from sqlalchemy import create_engine, text

from jini.config import Settings
from jini.identity.zitadel_config import ConfigSettings, Zitadel, ZitadelConfigError
from jini.log_config import configure_logging

logger = logging.getLogger("jini.demo_account")

USERNAMES = ("demo", "e2e", "e2e-passkey")


class DemoSettings(ConfigSettings):
    demo_password: SecretStr = SecretStr("")


def create_in_zitadel(zitadel: Zitadel, username: str, password: SecretStr) -> str:
    found = zitadel.call(
        "POST",
        "/v2/users",
        {
            "queries": [
                {
                    "userNameQuery": {
                        "userName": username,
                        "method": "TEXT_QUERY_METHOD_EQUALS",
                    }
                }
            ]
        },
    ).get("result", [])
    if found:
        return str(found[0]["userId"])
    created_resource = zitadel.call(
        "POST",
        "/v2/users/human",
        {
            "username": username,
            "profile": {"givenName": "Compte", "familyName": "Démo"},
            "email": {"email": f"{username}@jini.localhost", "isVerified": True},
            "password": {"password": password.get_secret_value(), "changeRequired": False},
        },
    )
    logger.info("Utilisateur de démonstration créé dans Zitadel")
    return str(created_resource["userId"])


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    founder = "--founder" in (sys.argv[1:] if argv is None else argv)
    app_settings = DemoSettings()
    if app_settings.environment not in ("local", "ci"):
        logger.error("Compte de démonstration refusé hors du local et de la CI")
        return 1
    if not app_settings.demo_password.get_secret_value():
        logger.error("JINI_DEMO_PASSWORD manquant")
        return 1
    zitadel = Zitadel(app_settings)
    try:
        subs = [
            create_in_zitadel(zitadel, username, app_settings.demo_password)
            for username in USERNAMES
        ]
    except ZitadelConfigError as exc:
        logger.error("Compte de démonstration impossible : %s", exc)
        return 1
    finally:
        zitadel.close()
    engine = create_engine(Settings().app_database_url(), hide_parameters=True)
    try:
        with engine.begin() as connection:
            for username, sub in zip(USERNAMES, subs, strict=True):
                connection.execute(
                    text(
                        "INSERT INTO jini.users (idp_subject) VALUES (:sub) "
                        "ON CONFLICT (idp_subject) DO NOTHING"
                    ),
                    {"sub": sub},
                )
                # Fiche fictive : l'annuaire montre au moins ces comptes en local (#20).
                connection.execute(
                    text(
                        "INSERT INTO jini.person_profiles (user_id, given_name, family_name) "
                        "SELECT id, 'Compte', :family FROM jini.users WHERE idp_subject = :sub "
                        "ON CONFLICT (user_id) DO NOTHING"
                    ),
                    {"sub": sub, "family": username},
                )
            if founder:
                # Qualité sans décision ni initialisation : comptée telle quelle (local seulement).
                connection.execute(
                    text(
                        "INSERT INTO jini.capacity_assignments (user_id, capacity, started_at) "
                        "SELECT u.id, 'founder', now() FROM jini.users u "
                        "WHERE u.idp_subject = :sub AND NOT EXISTS ("
                        "SELECT 1 FROM jini.capacity_assignments c WHERE c.user_id = u.id "
                        "AND c.capacity = 'founder' AND c.ended_at IS NULL)"
                    ),
                    {"sub": subs[0]},
                )
                logger.info("Compte « demo » : qualité de fondateur (passkey exigée)")
    finally:
        engine.dispose()
    logger.info("Comptes de démonstration prêts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
