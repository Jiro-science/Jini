"""Configuration versionnée de Zitadel (ticket #11, SPEC §10.2, ADR-0011).

Lancé par le service `zitadel-config` après le démarrage de Zitadel, avec le jeton du compte de
service créé par la première instance. Idempotent : chaque lancement remet Zitadel dans l'état
décrit ici (politique de connexion, projet, application OIDC). L'identifiant et le secret du
client OIDC sont écrits dans le volume privé lu par l'API ; le secret n'est régénéré que s'il
manque. Rien n'est journalisé du secret ni du jeton.

Usage : `python -m jini.identity.zitadel_config`.
"""

import logging
import os
import sys
from pathlib import Path
from typing import Any, Literal

import httpx2 as httpx
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from jini.identity.oidc import adresse_apres_deconnexion, adresse_retour
from jini.journalisation import configurer_journalisation

journal = logging.getLogger("jini.zitadel_config")

NOM_PROJET = "Jini"
NOM_APPLICATION = "Jini web"

# Politique de connexion de l'instance (SPEC §10.2, D19) : second facteur obligatoire pour tous,
# passkeys autorisées (exigées pour les rôles sensibles par Jini via `amr`, ticket #15), TOTP et
# clés de sécurité comme second facteur, jamais de SMS ni de code par mail ; aucune inscription
# libre ni fournisseur externe ; pas d'indice sur l'existence d'un identifiant.
POLITIQUE_CONNEXION: dict[str, Any] = {
    "allowUsernamePassword": True,
    "allowRegister": False,
    "allowExternalIdp": False,
    "forceMfa": True,
    "forceMfaLocalOnly": False,
    "passwordlessType": "PASSWORDLESS_TYPE_ALLOWED",
    "hidePasswordReset": False,
    "ignoreUnknownUsernames": True,
    "allowDomainDiscovery": False,
    "disableLoginWithEmail": False,
    "disableLoginWithPhone": True,
    "passwordCheckLifetime": "864000s",
    "externalLoginCheckLifetime": "864000s",
    "mfaInitSkipLifetime": "0s",
    "secondFactorCheckLifetime": "64800s",
    "multiFactorCheckLifetime": "43200s",
}
# Verrouillage d'un compte après 5 mots de passe ou 5 codes de second facteur faux (décision du
# porteur, 9 novembre 2026) ; déblocage par l'administrateur technique.
POLITIQUE_VERROUILLAGE: dict[str, Any] = {"maxPasswordAttempts": 5, "maxOtpAttempts": 5}
SECONDS_FACTEURS = {"SECOND_FACTOR_TYPE_OTP", "SECOND_FACTOR_TYPE_U2F"}
FACTEURS_MULTIPLES = {"MULTI_FACTOR_TYPE_U2F_WITH_VERIFICATION"}


# Identifiants des erreurs « aucun changement » de Zitadel (connexion, application, verrouillage).
SANS_CHANGEMENT = ("INSTANCE-5M9vdd", "COMMAND-1m88i", "INSTANCE-0psjF")


class ReglagesConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JINI_", extra="ignore")

    environment: Literal["local", "ci", "staging", "production"] = "local"
    app_url: str = "http://127.0.0.1:8080"
    zitadel_api_url: str = "http://zitadel:8080"
    auth_host: str = "auth.localhost"
    zitadel_pat_file: Path = Path("/zitadel/bootstrap/jini-config.pat")
    oidc_client_dir: Path = Path("/var/lib/jini/oidc")
    delai_secondes: float = Field(default=15, gt=0)

    @property
    def mode_developpement(self) -> bool:
        """Zitadel n'accepte une adresse de retour en http qu'en « mode développement »."""
        return self.environment in ("local", "ci")


class ZitadelConfigError(RuntimeError):
    """Refus de Zitadel. Ne garde que le statut et l'identifiant d'erreur : jamais le corps de
    la réponse, qui peut contenir un identifiant ou une adresse mail (journaux, sécurité n°11)."""

    def __init__(self, requete: str, statut: int, identifiant: str) -> None:
        super().__init__(f"{requete} : {statut} ({identifiant})")
        self.identifiant = identifiant


class Zitadel:
    def __init__(self, reglages: ReglagesConfig, transport: httpx.BaseTransport | None = None):
        jeton = reglages.zitadel_pat_file.read_text(encoding="utf-8").strip()
        self._http = httpx.Client(
            base_url=reglages.zitadel_api_url,
            headers={
                # Zitadel choisit l'instance d'après le domaine demandé.
                "Host": reglages.auth_host,
                "Authorization": f"Bearer {jeton}",
                "Content-Type": "application/json",
                # Messages d'erreur en anglais, quelle que soit la langue de l'instance.
                "Accept-Language": "en",
            },
            timeout=reglages.delai_secondes,
            transport=transport,
        )

    def appeler(self, methode: str, chemin: str, corps: dict[str, Any] | None = None) -> Any:
        reponse = self._http.request(methode, chemin, json=corps)
        if reponse.status_code >= 400:
            identifiant = "inconnu"
            try:
                details = reponse.json().get("details") or [{}]
                identifiant = str(details[0].get("id", "inconnu"))
            except (ValueError, AttributeError, IndexError):
                pass
            raise ZitadelConfigError(f"{methode} {chemin}", reponse.status_code, identifiant)
        return reponse.json() if reponse.content else {}

    def modifier(self, methode: str, chemin: str, corps: dict[str, Any]) -> None:
        """Mise à jour idempotente : Zitadel refuse une modification qui ne change rien, ce qui
        signifie « déjà à jour ». Reconnu par l'identifiant de l'erreur, pas par son message."""
        try:
            self.appeler(methode, chemin, corps)
        except ZitadelConfigError as erreur:
            if erreur.identifiant not in SANS_CHANGEMENT:
                raise

    def fermer(self) -> None:
        self._http.close()


def configurer_politique(zitadel: Zitadel) -> None:
    actuelle = zitadel.appeler("GET", "/admin/v1/policies/login")["policy"]
    zitadel.modifier("PUT", "/admin/v1/policies/login", POLITIQUE_CONNEXION)
    for facteur in SECONDS_FACTEURS - set(actuelle.get("secondFactors", [])):
        zitadel.appeler("POST", "/admin/v1/policies/login/second_factors", {"type": facteur})
    for facteur in set(actuelle.get("secondFactors", [])) - SECONDS_FACTEURS:
        zitadel.appeler("DELETE", f"/admin/v1/policies/login/second_factors/{facteur}")
    for facteur in FACTEURS_MULTIPLES - set(actuelle.get("multiFactors", [])):
        zitadel.appeler("POST", "/admin/v1/policies/login/multi_factors", {"type": facteur})
    for facteur in set(actuelle.get("multiFactors", [])) - FACTEURS_MULTIPLES:
        zitadel.appeler("DELETE", f"/admin/v1/policies/login/multi_factors/{facteur}")
    zitadel.modifier("PUT", "/admin/v1/policies/password/lockout", POLITIQUE_VERROUILLAGE)
    # Interface de connexion en français, comme Jini.
    if zitadel.appeler("GET", "/admin/v1/languages/default").get("language") != "fr":
        zitadel.appeler("PUT", "/admin/v1/languages/default/fr", {})
    journal.info("Politiques de connexion et de verrouillage appliquées")


def _requete_nom(nom: str) -> dict[str, Any]:
    return {"queries": [{"nameQuery": {"name": nom, "method": "TEXT_QUERY_METHOD_EQUALS"}}]}


def configurer_projet(zitadel: Zitadel) -> str:
    trouves = zitadel.appeler("POST", "/management/v1/projects/_search", _requete_nom(NOM_PROJET))
    if trouves.get("result"):
        return str(trouves["result"][0]["id"])
    cree = zitadel.appeler("POST", "/management/v1/projects", {"name": NOM_PROJET})
    journal.info("Projet créé")
    return str(cree["id"])


def config_oidc(reglages: ReglagesConfig) -> dict[str, Any]:
    return {
        "redirectUris": [adresse_retour(reglages.app_url)],
        "postLogoutRedirectUris": [adresse_apres_deconnexion(reglages.app_url)],
        "responseTypes": ["OIDC_RESPONSE_TYPE_CODE"],
        "grantTypes": ["OIDC_GRANT_TYPE_AUTHORIZATION_CODE"],
        "appType": "OIDC_APP_TYPE_WEB",
        "authMethodType": "OIDC_AUTH_METHOD_TYPE_BASIC",
        "accessTokenType": "OIDC_TOKEN_TYPE_BEARER",
        "devMode": reglages.mode_developpement,
        "idTokenRoleAssertion": False,
        "idTokenUserinfoAssertion": False,
        "accessTokenRoleAssertion": False,
        "clockSkew": "0s",
    }


def _ecrire(dossier: Path, nom: str, contenu: str) -> None:
    """Écriture atomique, lisible par le seul propriétaire et son groupe."""
    temporaire = dossier / f".{nom}.tmp"
    descripteur = os.open(temporaire, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(descripteur, "w", encoding="utf-8") as fichier:
        fichier.write(contenu + "\n")
    os.replace(temporaire, dossier / nom)


def configurer_application(zitadel: Zitadel, reglages: ReglagesConfig, projet: str) -> None:
    dossier = reglages.oidc_client_dir
    config = config_oidc(reglages)
    trouvees = zitadel.appeler(
        "POST", f"/management/v1/projects/{projet}/apps/_search", _requete_nom(NOM_APPLICATION)
    ).get("result", [])
    if not trouvees:
        cree = zitadel.appeler(
            "POST",
            f"/management/v1/projects/{projet}/apps/oidc",
            {"name": NOM_APPLICATION, **config},
        )
        _ecrire(dossier, "client_id", cree["clientId"])
        _ecrire(dossier, "client_secret", cree["clientSecret"])
        journal.info("Application OIDC créée")
        return

    application = trouvees[0]
    application_id = application["id"]
    zitadel.modifier(
        "PUT", f"/management/v1/projects/{projet}/apps/{application_id}/oidc_config", config
    )
    _ecrire(dossier, "client_id", application["oidcConfig"]["clientId"])
    if not (dossier / "client_secret").exists():
        secret = zitadel.appeler(
            "POST",
            f"/management/v1/projects/{projet}/apps/{application_id}"
            "/oidc_config/_generate_client_secret",
            {},
        )["clientSecret"]
        _ecrire(dossier, "client_secret", secret)
        journal.info("Secret du client OIDC régénéré (fichier absent)")
    journal.info("Application OIDC à jour")


def main() -> int:
    configurer_journalisation()
    reglages = ReglagesConfig()
    zitadel = Zitadel(reglages)
    try:
        configurer_politique(zitadel)
        projet = configurer_projet(zitadel)
        configurer_application(zitadel, reglages, projet)
    except (ZitadelConfigError, httpx.HTTPError) as erreur:
        journal.error("Configuration de Zitadel impossible : %s", erreur)
        return 1
    finally:
        zitadel.fermer()
    return 0


if __name__ == "__main__":
    sys.exit(main())
