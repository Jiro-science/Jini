"""Compte de démonstration, en local et en CI uniquement (jamais sur un serveur).

Crée l'utilisateur « demo » dans Zitadel (mot de passe donné par JINI_DEMO_PASSWORD) et son
compte Jini relié par `idp_subject`, pour se connecter en développement et pour le test
Playwright du parcours de connexion. Les vrais comptes naîtront de l'initialisation (#16) et de
l'inscription (#19). Le second facteur est enregistré par la personne à sa première connexion.

Usage : `python -m jini.identity.compte_demo` (service `compte-demo`, profil Compose « demo »).
"""

import logging
import sys

from pydantic import SecretStr
from sqlalchemy import create_engine, text

from jini.config import Settings
from jini.identity.zitadel_config import ReglagesConfig, Zitadel, ZitadelConfigError
from jini.journalisation import configurer_journalisation

journal = logging.getLogger("jini.compte_demo")

NOM_UTILISATEUR = "demo"


class ReglagesDemo(ReglagesConfig):
    demo_password: SecretStr = SecretStr("")


def creer_dans_zitadel(zitadel: Zitadel, mot_de_passe: SecretStr) -> str:
    trouves = zitadel.appeler(
        "POST",
        "/v2/users",
        {
            "queries": [
                {
                    "userNameQuery": {
                        "userName": NOM_UTILISATEUR,
                        "method": "TEXT_QUERY_METHOD_EQUALS",
                    }
                }
            ]
        },
    ).get("result", [])
    if trouves:
        return str(trouves[0]["userId"])
    cree = zitadel.appeler(
        "POST",
        "/v2/users/human",
        {
            "username": NOM_UTILISATEUR,
            "profile": {"givenName": "Compte", "familyName": "Démo"},
            "email": {"email": "demo@jini.localhost", "isVerified": True},
            "password": {"password": mot_de_passe.get_secret_value(), "changeRequired": False},
        },
    )
    journal.info("Utilisateur de démonstration créé dans Zitadel")
    return str(cree["userId"])


def main() -> int:
    configurer_journalisation()
    reglages = ReglagesDemo()
    if reglages.environment not in ("local", "ci"):
        journal.error("Compte de démonstration refusé hors du local et de la CI")
        return 1
    if not reglages.demo_password.get_secret_value():
        journal.error("JINI_DEMO_PASSWORD manquant")
        return 1
    zitadel = Zitadel(reglages)
    try:
        sub = creer_dans_zitadel(zitadel, reglages.demo_password)
    except ZitadelConfigError as erreur:
        journal.error("Compte de démonstration impossible : %s", erreur)
        return 1
    finally:
        zitadel.fermer()
    moteur = create_engine(Settings().app_database_url())
    try:
        with moteur.begin() as connexion:
            connexion.execute(
                text(
                    "INSERT INTO jini.users (idp_subject) VALUES (:sub) "
                    "ON CONFLICT (idp_subject) DO NOTHING"
                ),
                {"sub": sub},
            )
    finally:
        moteur.dispose()
    journal.info("Compte de démonstration prêt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
