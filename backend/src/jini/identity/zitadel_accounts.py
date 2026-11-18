"""Comptes des personnes dans Zitadel, par le compte de service de l'API (ADR-0020).

Seules les opérations dont Jini a besoin : retrouver ou créer un compte, savoir s'il est
activé, obtenir un code d'invitation, compter ses passkeys et lire son identifiant de connexion
(ADR-0023). Le code est rendu à l'appelant, qui l'envoie dans un mail
typé (ADR-0022) : Jini ne l'écrit nulle part et ne le journalise jamais.

Les erreurs de Zitadel ne gardent que le statut et l'identifiant d'erreur
(`ZitadelConfigError`) : jamais le corps de la réponse, qui peut contenir une adresse mail.
"""

from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx2 as httpx

from jini.config import Settings
from jini.identity.zitadel_config import ConfigSettings, Zitadel, ZitadelConfigError
from jini.mail.variables import InvitationCode


class IdentityAccounts(Protocol):
    """Interface remplaçable par un faux dans les tests."""

    def ensure_person(self, given_name: str, family_name: str, email: str) -> str: ...

    def is_activated(self, subject: str) -> bool: ...

    def invitation_code(self, subject: str) -> InvitationCode: ...


class AccountDirectory(IdentityAccounts, Protocol):
    """Comptes gérés depuis l'application : invitation d'un actionnaire, départ (#24)."""

    def deactivate(self, subject: str) -> None: ...


class PasskeyRegistry(Protocol):
    """Passkeys d'une personne (ADR-0023), remplaçable par un faux dans les tests."""

    def passkey_count(self, subject: str) -> int: ...

    def login_name(self, subject: str) -> str: ...


class ZitadelAccounts:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        if settings.zitadel_service_token_file is None:
            raise RuntimeError("JINI_ZITADEL_SERVICE_TOKEN_FILE manquant (ADR-0020)")
        self._zitadel = Zitadel(
            ConfigSettings(
                environment=settings.environment,
                zitadel_api_url=settings.zitadel_api_url,
                auth_host=urlsplit(settings.oidc_issuer).hostname or "",
                zitadel_pat_file=settings.zitadel_service_token_file,
            ),
            transport,
        )

    def _find_by_email(self, email: str) -> str | None:
        query = {"emailAddress": email, "method": "TEXT_QUERY_METHOD_EQUALS_IGNORE_CASE"}
        found: list[dict[str, Any]] = self._zitadel.call(
            "POST", "/v2/users", {"queries": [{"emailQuery": query}]}
        ).get("result", [])
        return str(found[0]["userId"]) if found else None

    def ensure_person(self, given_name: str, family_name: str, email: str) -> str:
        """Compte existant (même adresse) ou nouveau compte sans mot de passe, à activer par
        l'invitation. L'adresse est tenue pour vérifiée : le fichier qui la donne a été relu
        par le Président et un fondateur (ADR-0022)."""
        existing = self._find_by_email(email)
        if existing is not None:
            return existing
        created = self._zitadel.call(
            "POST",
            "/v2/users/human",
            {
                "username": email,
                "profile": {"givenName": given_name, "familyName": family_name},
                "email": {"email": email, "isVerified": True},
            },
        )
        return str(created["userId"])

    def is_activated(self, subject: str) -> bool:
        """Activé = au moins un moyen de connexion enregistré (mot de passe, passkey…)."""
        methods = self._zitadel.call("GET", f"/v2/users/{subject}/authentication_methods")
        return bool(methods.get("authMethodTypes"))

    def invitation_code(self, subject: str) -> InvitationCode:
        created = self._zitadel.call("POST", f"/v2/users/{subject}/invite_code", {"returnCode": {}})
        return InvitationCode(str(created["inviteCode"]))

    def passkey_count(self, subject: str) -> int:
        """Passkeys enregistrées (clés de sécurité comprises, ADR-0019)."""
        found = self._zitadel.call("POST", f"/v2/users/{subject}/passkeys/_search", {})
        return len(found.get("result", []))

    def deactivate(self, subject: str) -> None:
        """Départ d'un collaborateur (#24) : le compte ne peut plus se connecter."""
        self._zitadel.call("POST", f"/v2/users/{subject}/deactivate", {})

    def login_name(self, subject: str) -> str:
        """Identifiant de connexion, pour ouvrir la page d'ajout d'une passkey de Zitadel."""
        user = self._zitadel.call("GET", f"/v2/users/{subject}").get("user", {})
        name = user.get("preferredLoginName")
        if not isinstance(name, str) or not name:
            raise ZitadelConfigError("GET /v2/users/{id}", 200, "NO_LOGIN_NAME")
        return name

    def close(self) -> None:
        self._zitadel.close()
