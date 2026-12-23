"""Configuration du projet et des comptes techniques Zitadel (ADR-0011, ADR-0020).

Lancé avec le PAT d'un compte de service autorisé au niveau de l'organisation. Idempotent :
configure la politique de connexion de l'instance, le projet, l'application OIDC et le compte
de service de l'API. La politique de connexion exige des droits d'administration d'instance :
pour la démo Render, dont le PAT n'est valable que pour l'organisation, elle est désactivée
(`JINI_ZITADEL_CONFIGURE_POLICIES=false`) et réglée à la main dans la console.

L'identifiant et le secret du client OIDC, et le jeton du compte de service `jini-api`,
sont écrits dans des volumes privés lus par l'API ; rien n'est journalisé d'un secret ni d'un
jeton.

Usage : `python -m jini.identity.zitadel_config` ; `--branding` n'applique que l'apparence de la
page de connexion (démo Render).
"""

import logging
import os
import sys
from pathlib import Path
from typing import Any, Literal

import httpx2 as httpx
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from jini.identity.oidc import callback_url, passkey_return_url, post_logout_url
from jini.log_config import configure_logging

logger = logging.getLogger("jini.zitadel_config")

PROJECT_NAME = "Jini"
APPLICATION_NAME = "Jini web"
# Compte de service de l'API (ADR-0020) : gestionnaire des utilisateurs de l'organisation, rien
# d'autre (ni l'instance, ni les politiques, ni les projets).
SERVICE_USERNAME = "jini-api"
SERVICE_ROLES = ["ORG_USER_MANAGER"]
SERVICE_ACCOUNT_FILENAME = "token"

# Politique de connexion de l'instance (SPEC §10.2, D19) : second facteur obligatoire pour tous,
# passkeys autorisées (exigées pour les rôles sensibles par Jini via `amr`, ticket #15), TOTP et
# clés de sécurité comme second facteur, jamais de SMS ni de code par mail ; aucune inscription
# libre ni fournisseur externe ; pas d'indice sur l'existence d'un identifiant.
LOGIN_POLICY: dict[str, Any] = {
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
# Pas de verrouillage sur les mots de passe (porteur, 22/12/2026, audit M3) : l'identifiant est
# l'adresse mail, n'importe qui pourrait bloquer le Président ou un fondateur en tapant 5 mots de
# passe faux. Les tentatives sont freinées devant la page de connexion (règle de débit de
# Cloudflare, deploy/README.md). Les codes de second facteur, qui demandent d'abord le bon mot
# de passe, gardent leur verrouillage après 5 essais (porteur, 9/11/2026).
LOCKOUT_POLICY: dict[str, Any] = {"maxPasswordAttempts": 0, "maxOtpAttempts": 5}
SECOND_FACTORS = {"SECOND_FACTOR_TYPE_OTP", "SECOND_FACTOR_TYPE_U2F"}
MULTI_FACTORS = {"MULTI_FACTOR_TYPE_U2F_WITH_VERIFICATION"}


# Identifiants des erreurs « aucun changement » de Zitadel (connexion, application, verrouillage).
NO_CHANGE_ERRORS = ("INSTANCE-5M9vdd", "COMMAND-1m88i", "INSTANCE-0psjF")

# Apparence de la page de connexion (Login v2) : celle de Jini (frontend/src/index.css), fond
# blanc, vert TaxiPay pour les actions, thème clair seul, sans le filigrane de Zitadel.
LABEL_POLICY: dict[str, Any] = {
    "primaryColor": "#05824e",
    "backgroundColor": "#ffffff",
    "warnColor": "#bc332e",
    "fontColor": "#16263b",
    "primaryColorDark": "#05824e",
    "backgroundColorDark": "#ffffff",
    "warnColorDark": "#bc332e",
    "fontColorDark": "#16263b",
    "hideLoginNameSuffix": True,
    "disableWatermark": True,
    "themeMode": "THEME_MODE_LIGHT",
}


class ConfigSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JINI_", extra="ignore")

    environment: Literal["local", "ci", "staging", "production"] = "local"
    app_url: str = "http://127.0.0.1:8080"
    zitadel_api_url: str = "http://zitadel:8080"
    auth_host: str = "auth.localhost"
    zitadel_pat_file: Path = Path("/zitadel/bootstrap/jini-config.pat")
    oidc_client_dir: Path = Path("/var/lib/jini/oidc")
    service_token_dir: Path = Path("/var/lib/jini/zitadel")
    timeout_seconds: float = Field(default=15, gt=0)
    # Politiques globales de connexion : exigent des droits d'administration de l'instance.
    # Désactivées pour la démo Render, dont le PAT n'est valable que pour l'organisation.
    zitadel_configure_policies: bool = True
    # Logo TaxiPay de l'interface compilée, repris sur la page de connexion de Zitadel.
    zitadel_logo_file: Path = Path("/app/frontend/taxipay-logo.png")

    @property
    def dev_mode(self) -> bool:
        """Zitadel n'accepte une adresse de retour en http qu'en « mode développement »."""
        return self.environment in ("local", "ci")


class ZitadelConfigError(RuntimeError):
    """Refus de Zitadel. Ne garde que le statut et l'identifiant d'erreur : jamais le corps de
    la réponse, qui peut contenir un identifiant ou une adresse mail (journaux, sécurité n°11)."""

    def __init__(self, request: str, status: int, identifier: str) -> None:
        super().__init__(f"{request} : {status} ({identifier})")
        self.identifier = identifier


class Zitadel:
    def __init__(self, app_settings: ConfigSettings, transport: httpx.BaseTransport | None = None):
        token = app_settings.zitadel_pat_file.read_text(encoding="utf-8").strip()
        self._http = httpx.Client(
            base_url=app_settings.zitadel_api_url,
            headers={
                # Zitadel choisit l'instance d'après le domaine demandé.
                "Host": app_settings.auth_host,
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                # Messages d'erreur en anglais, quelle que soit la langue de l'instance.
                "Accept-Language": "en",
            },
            timeout=app_settings.timeout_seconds,
            transport=transport,
        )

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        response = self._http.request(method, path, json=body)
        if response.status_code >= 400:
            identifier = "inconnu"
            try:
                details = response.json().get("details") or [{}]
                identifier = str(details[0].get("id", "inconnu"))
            except (ValueError, AttributeError, IndexError):
                pass
            raise ZitadelConfigError(f"{method} {path}", response.status_code, identifier)
        return response.json() if response.content else {}

    def update(self, method: str, path: str, body: dict[str, Any]) -> None:
        """Mise à jour idempotente : Zitadel refuse une modification qui ne change rien, ce qui
        signifie « déjà à jour ». Reconnu par l'identifiant de l'erreur, pas par son message."""
        try:
            self.call(method, path, body)
        except ZitadelConfigError as exc:
            if exc.identifier not in NO_CHANGE_ERRORS:
                raise

    def upload(self, path: str, filename: str, content: bytes, media_type: str) -> None:
        """Envoi d'un fichier (multipart) : l'en-tête JSON du client est remplacé pour cet appel."""
        boundary = os.urandom(16).hex()
        body = (
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                f"Content-Type: {media_type}\r\n\r\n"
            ).encode()
            + content
            + f"\r\n--{boundary}--\r\n".encode()
        )
        response = self._http.post(
            path,
            content=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        if response.status_code >= 400:
            raise ZitadelConfigError(f"POST {path}", response.status_code, "inconnu")

    def close(self) -> None:
        self._http.close()


def login_policy(app_settings: ConfigSettings) -> dict[str, Any]:
    """Politique de connexion, avec l'adresse de retour par défaut : après l'ajout d'une passkey
    depuis « Mon compte », « Continuer » ramène dans Jini au lieu d'une page sans suite."""
    return {**LOGIN_POLICY, "defaultRedirectUri": passkey_return_url(app_settings.app_url)}


def configure_policies(zitadel: Zitadel, app_settings: ConfigSettings) -> None:
    current = zitadel.call("GET", "/admin/v1/policies/login")["policy"]
    zitadel.update("PUT", "/admin/v1/policies/login", login_policy(app_settings))
    for factor in SECOND_FACTORS - set(current.get("secondFactors", [])):
        zitadel.call("POST", "/admin/v1/policies/login/second_factors", {"type": factor})
    for factor in set(current.get("secondFactors", [])) - SECOND_FACTORS:
        zitadel.call("DELETE", f"/admin/v1/policies/login/second_factors/{factor}")
    for factor in MULTI_FACTORS - set(current.get("multiFactors", [])):
        zitadel.call("POST", "/admin/v1/policies/login/multi_factors", {"type": factor})
    for factor in set(current.get("multiFactors", [])) - MULTI_FACTORS:
        zitadel.call("DELETE", f"/admin/v1/policies/login/multi_factors/{factor}")
    zitadel.update("PUT", "/admin/v1/policies/password/lockout", LOCKOUT_POLICY)
    # Interface de connexion en français, comme Jini.
    if zitadel.call("GET", "/admin/v1/languages/default").get("language") != "fr":
        zitadel.call("PUT", "/admin/v1/languages/default/fr", {})
    logger.info("Politiques de connexion et de verrouillage appliquées")


def _name_query(name: str) -> dict[str, Any]:
    return {"queries": [{"nameQuery": {"name": name, "method": "TEXT_QUERY_METHOD_EQUALS"}}]}


def configure_branding(zitadel: Zitadel, app_settings: ConfigSettings) -> None:
    """Apparence de la page de connexion pour l'organisation : couleurs et logo de Jini.

    Niveau organisation (API de gestion) : possible avec le PAT de la démo Render, qui n'a pas
    les droits d'instance. Zitadel modifie un brouillon, publié par « _activate » ; rien n'est
    publié si tout est déjà en place.
    """
    preview = zitadel.call("GET", "/management/v1/policies/label/_preview")["policy"]
    if preview.get("isDefault", False):
        zitadel.call("POST", "/management/v1/policies/label", LABEL_POLICY)
    elif _differs(preview):
        zitadel.call("PUT", "/management/v1/policies/label", LABEL_POLICY)
    if not preview.get("logoUrl"):
        if app_settings.zitadel_logo_file.is_file():
            zitadel.upload(
                "/assets/v1/org/policy/label/logo",
                "taxipay-logo.png",
                app_settings.zitadel_logo_file.read_bytes(),
                "image/png",
            )
        else:
            logger.info("zitadel_config.logo_missing")
    active = zitadel.call("GET", "/management/v1/policies/label")["policy"]
    if active.get("isDefault", False) or _differs(active) or not active.get("logoUrl"):
        zitadel.call("POST", "/management/v1/policies/label/_activate", {})
        logger.info("zitadel_config.branding_activated")


def _differs(policy: dict[str, Any]) -> bool:
    return any(policy.get(key) != value for key, value in LABEL_POLICY.items())


def configure_project(zitadel: Zitadel) -> str:
    found = zitadel.call("POST", "/management/v1/projects/_search", _name_query(PROJECT_NAME))
    if found.get("result"):
        return str(found["result"][0]["id"])
    created_resource = zitadel.call("POST", "/management/v1/projects", {"name": PROJECT_NAME})
    logger.info("Projet créé")
    return str(created_resource["id"])


def config_oidc(app_settings: ConfigSettings) -> dict[str, Any]:
    return {
        "redirectUris": [callback_url(app_settings.app_url)],
        "postLogoutRedirectUris": [post_logout_url(app_settings.app_url)],
        "responseTypes": ["OIDC_RESPONSE_TYPE_CODE"],
        "grantTypes": ["OIDC_GRANT_TYPE_AUTHORIZATION_CODE"],
        "appType": "OIDC_APP_TYPE_WEB",
        "authMethodType": "OIDC_AUTH_METHOD_TYPE_BASIC",
        "accessTokenType": "OIDC_TOKEN_TYPE_BEARER",
        "devMode": app_settings.dev_mode,
        "idTokenRoleAssertion": False,
        "idTokenUserinfoAssertion": False,
        "accessTokenRoleAssertion": False,
        "clockSkew": "0s",
    }


def _write(directory: Path, name: str, content: str) -> None:
    """Écriture atomique, lisible par le seul propriétaire et son groupe."""
    directory.mkdir(parents=True, exist_ok=True)
    temp_path = directory / f".{name}.tmp"
    fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(content + "\n")
    os.replace(temp_path, directory / name)


def configure_application(zitadel: Zitadel, app_settings: ConfigSettings, project: str) -> None:
    directory = app_settings.oidc_client_dir
    config = config_oidc(app_settings)
    found_apps = zitadel.call(
        "POST", f"/management/v1/projects/{project}/apps/_search", _name_query(APPLICATION_NAME)
    ).get("result", [])
    if not found_apps:
        created_resource = zitadel.call(
            "POST",
            f"/management/v1/projects/{project}/apps/oidc",
            {"name": APPLICATION_NAME, **config},
        )
        _write(directory, "client_id", created_resource["clientId"])
        _write(directory, "client_secret", created_resource["clientSecret"])
        logger.info("Application OIDC créée")
        return

    application = found_apps[0]
    application_id = application["id"]
    zitadel.update(
        "PUT", f"/management/v1/projects/{project}/apps/{application_id}/oidc_config", config
    )
    _write(directory, "client_id", application["oidcConfig"]["clientId"])
    if not (directory / "client_secret").exists():
        secret = zitadel.call(
            "POST",
            f"/management/v1/projects/{project}/apps/{application_id}"
            "/oidc_config/_generate_client_secret",
            {},
        )["clientSecret"]
        _write(directory, "client_secret", secret)
        logger.info("Secret du client OIDC régénéré (fichier absent)")
    logger.info("Application OIDC à jour")


def _find_user(zitadel: Zitadel, username: str) -> str | None:
    found = zitadel.call(
        "POST",
        "/v2/users",
        {
            "queries": [
                {"userNameQuery": {"userName": username, "method": "TEXT_QUERY_METHOD_EQUALS"}}
            ]
        },
    ).get("result", [])
    return str(found[0]["userId"]) if found else None


def configure_service_account(zitadel: Zitadel, app_settings: ConfigSettings) -> None:
    """Compte machine `jini-api`, membre de l'organisation avec ORG_USER_MANAGER seulement."""
    user_id = _find_user(zitadel, SERVICE_USERNAME)
    if user_id is None:
        user_id = str(
            zitadel.call(
                "POST",
                "/management/v1/users/machine",
                {
                    "userName": SERVICE_USERNAME,
                    "name": "Jini API",
                    "description": "Compte de service de l'API Jini (ADR-0020)",
                    "accessTokenType": "ACCESS_TOKEN_TYPE_BEARER",
                },
            )["userId"]
        )
        logger.info("Compte de service de l'API créé")
    members = zitadel.call(
        "POST",
        "/management/v1/orgs/me/members/_search",
        {"queries": [{"userIdQuery": {"userId": user_id}}]},
    ).get("result", [])
    if members:
        zitadel.update("PUT", f"/management/v1/orgs/me/members/{user_id}", {"roles": SERVICE_ROLES})
    else:
        zitadel.call(
            "POST", "/management/v1/orgs/me/members", {"userId": user_id, "roles": SERVICE_ROLES}
        )
    directory = app_settings.service_token_dir
    if (directory / SERVICE_ACCOUNT_FILENAME).exists():
        return
    # Fichier absent : les jetons précédents sont révoqués, un seul jeton valide à la fois.
    for token in zitadel.call("POST", f"/management/v1/users/{user_id}/pats/_search", {}).get(
        "result", []
    ):
        zitadel.call("DELETE", f"/management/v1/users/{user_id}/pats/{token['id']}")
    created = zitadel.call("POST", f"/management/v1/users/{user_id}/pats", {})
    _write(directory, SERVICE_ACCOUNT_FILENAME, created["token"])
    logger.info("Jeton du compte de service émis (fichier absent)")


def main() -> int:
    configure_logging()
    app_settings = ConfigSettings()
    zitadel = Zitadel(app_settings)
    try:
        if "--branding" in sys.argv[1:]:
            # Démo Render : seule l'apparence, lancée depuis le poste du porteur avec le PAT
            # de l'organisation ; ni secret OIDC ni jeton n'est écrit.
            configure_branding(zitadel, app_settings)
            return 0
        if app_settings.zitadel_configure_policies:
            configure_policies(zitadel, app_settings)
        else:
            # Démo Render : le PAT de l'organisation n'a pas les droits d'instance ; la politique
            # de connexion (dont l'adresse de retour des passkeys) est réglée à la main.
            logger.info("zitadel_config.policies_skipped")
        configure_branding(zitadel, app_settings)
        project = configure_project(zitadel)
        configure_application(zitadel, app_settings, project)
        configure_service_account(zitadel, app_settings)
    except (ZitadelConfigError, httpx.HTTPError) as exc:
        logger.error("Configuration de Zitadel impossible : %s", exc)
        return 1
    finally:
        zitadel.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
