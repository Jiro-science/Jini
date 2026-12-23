"""Comptes des personnes dans Zitadel, par le compte de service de l'API (ADR-0020).

Seules les opérations dont Jini a besoin : retrouver ou créer un compte, savoir s'il est
activé, obtenir un code d'invitation, compter ses passkeys et lire son identifiant de connexion
(ADR-0023). Le code est rendu à l'appelant, qui l'envoie dans un mail
typé (ADR-0022) : Jini ne l'écrit nulle part et ne le journalise jamais.

Les erreurs de Zitadel ne gardent que le statut et l'identifiant d'erreur
(`ZitadelConfigError`) : jamais le corps de la réponse, qui peut contenir une adresse mail.
"""

import secrets
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx2 as httpx

from jini.config import Settings
from jini.identity.zitadel_config import ConfigSettings, Zitadel, ZitadelConfigError
from jini.mail.variables import InvitationCode, RecoveryCode

# Facteurs qu'une réinitialisation retire (ADR-0052) ; le mot de passe reste.
FACTOR_METHODS = frozenset(
    {
        "AUTHENTICATION_METHOD_TYPE_PASSKEY",
        "AUTHENTICATION_METHOD_TYPE_U2F",
        "AUTHENTICATION_METHOD_TYPE_TOTP",
        "AUTHENTICATION_METHOD_TYPE_OTP_SMS",
        "AUTHENTICATION_METHOD_TYPE_OTP_EMAIL",
    }
)


class IdentityAccounts(Protocol):
    """Interface remplaçable par un faux dans les tests."""

    def ensure_person(self, given_name: str, family_name: str, email: str) -> str: ...

    def is_activated(self, subject: str) -> bool: ...

    def invitation_code(self, subject: str) -> InvitationCode: ...


class AccountDirectory(IdentityAccounts, Protocol):
    """Comptes gérés depuis l'application : invitation d'un associé, départ (#24)."""

    def deactivate(self, subject: str) -> None: ...


class PasskeyRegistry(Protocol):
    """Passkeys d'une personne (ADR-0023), remplaçable par un faux dans les tests."""

    def passkey_count(self, subject: str) -> int: ...

    def login_name(self, subject: str) -> str: ...


class FactorResetter(Protocol):
    """Réinitialisation des facteurs (ADR-0052, #70), remplaçable par un faux dans les tests."""

    def end_sessions(self, subject: str) -> int: ...

    def remove_factors(self, subject: str) -> int: ...

    def lock_password(self, subject: str) -> None: ...

    def recovery_code(self, subject: str) -> RecoveryCode: ...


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

    def end_sessions(self, subject: str) -> int:
        """Ferme toutes les sessions de la personne chez Zitadel ; renvoie leur nombre."""
        found = self._zitadel.call(
            "POST", "/v2/sessions/search", {"queries": [{"userIdQuery": {"id": subject}}]}
        )
        sessions = [str(s["id"]) for s in found.get("sessions", [])]
        for session in sessions:
            self._zitadel.call("DELETE", f"/v2/sessions/{session}", {})
        return len(sessions)

    def remove_factors(self, subject: str) -> int:
        """Retire passkeys, clés U2F, TOTP et codes par SMS ou mail ; renvoie le nombre retiré.

        Vérifie ensuite qu'il n'en reste aucun : une réinitialisation incomplète lève
        `ZitadelConfigError`, jamais un succès annoncé à tort."""
        removed = 0
        user = f"/v2/users/{subject}"
        for passkey in self._zitadel.call("POST", f"{user}/passkeys/_search", {}).get("result", []):
            self._zitadel.call("DELETE", f"{user}/passkeys/{passkey['id']}")
            removed += 1
        factors = self._zitadel.call("POST", f"{user}/authentication_factors/_search", {})
        for factor in factors.get("result", []):
            if "u2f" in factor:
                self._zitadel.call("DELETE", f"{user}/u2f/{factor['u2f']['id']}")
            elif "otp" in factor:
                self._zitadel.call("DELETE", f"{user}/totp")
            elif "otpSms" in factor:
                self._zitadel.call("DELETE", f"{user}/otp_sms")
            elif "otpEmail" in factor:
                self._zitadel.call("DELETE", f"{user}/otp_email")
            else:
                continue
            removed += 1
        left = self._zitadel.call("GET", f"{user}/authentication_methods")
        if FACTOR_METHODS & set(left.get("authMethodTypes", [])):
            raise ZitadelConfigError(f"GET {user}/authentication_methods", 200, "FACTORS_LEFT")
        return removed

    def lock_password(self, subject: str) -> None:
        """Remplace le mot de passe par un secret aléatoire jeté aussitôt : l'ancien, peut-être
        connu de celui qui a l'appareil perdu, ne sert plus (audit E3, porteur 22/12/2026). La
        personne choisit le sien avec le code de récupération."""
        secret = f"{secrets.token_urlsafe(48)}Aa9!"
        self._zitadel.call(
            "POST",
            f"/v2/users/{subject}/password",
            {"newPassword": {"password": secret, "changeRequired": False}},
        )

    def recovery_code(self, subject: str) -> RecoveryCode:
        """Code pour choisir un nouveau mot de passe, rendu à Jini qui l'envoie par un mail typé
        (jamais par Zitadel, jamais journalisé)."""
        created = self._zitadel.call(
            "POST", f"/v2/users/{subject}/password_reset", {"returnCode": {}}
        )
        return RecoveryCode(str(created["verificationCode"]))

    def close(self) -> None:
        self._zitadel.close()
