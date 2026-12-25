"""Configuration lue depuis les variables d'environnement (jamais de secret dans le code)."""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JINI_", extra="ignore")

    environment: Literal["local", "ci", "staging", "production"] = "local"
    # La documentation interactive de l'API expose la surface d'attaque : désactivée par défaut.
    api_docs_enabled: bool = False

    # Base de données. Deux rôles distincts (SPEC §10.4) :
    # - le rôle des migrations possède le schéma et exécute Alembic ;
    # - le rôle applicatif lit, insère et met à jour, sans droit DELETE.
    db_host: str = "db"
    db_port: int = 5432
    # TLS PostgreSQL : `require` pour les connexions internes Render ; `disable` en local.
    db_sslmode: Literal["disable", "require"] = "disable"
    db_name: str = "jini"
    db_app_user: str = "jini_app"
    db_app_password: SecretStr | None = None
    db_migrator_user: str = "jini_migrator"
    db_migrator_password: SecretStr | None = None
    # Rôle de purge (ADR-0010) : DELETE uniquement sur les tables techniques en fin de conservation.
    db_purge_user: str = "jini_purge"
    db_purge_password: SecretStr | None = None

    # Adresse publique de l'outil : seule information mise dans les mails (lien vers Jini).
    app_url: str = "http://127.0.0.1:8080"

    # Envoi des mails : SMTP (local/production) ou API HTTPS Resend (Render Free).
    mail_from: str = "noreply@taxipay-gabon.ga"
    mail_provider: Literal["smtp", "resend"] = "smtp"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    resend_api_key: SecretStr | None = None

    # Connexion OIDC via Zitadel (SPEC §10.2) : Jini est un client confidentiel (BFF).
    # L'identifiant et le secret client sont générés par Zitadel lors de la configuration
    # versionnée ; ils arrivent par des fichiers d'un volume privé monté en lecture seule
    # (ADR-0011), jamais par le dépôt. Un identifiant peut aussi être donné directement.
    oidc_issuer: str = "http://auth.localhost:8080"
    oidc_client_id: str | None = None
    oidc_client_id_file: Path | None = None
    oidc_client_secret_file: Path | None = None
    # Compte de service de l'API (ADR-0020) : gestion des comptes de l'organisation seulement ;
    # jeton lu dans un fichier d'un volume privé, jamais par une variable ni par le dépôt.
    zitadel_api_url: str = "http://zitadel:8080"
    zitadel_service_token_file: Path | None = None

    # Sessions (porteur, 24/12/2026, ADR-0062) : fin après inactivité, plus courte pour un rôle
    # sensible (la plus courte des deux s'applique alors) ; durée maximale depuis la connexion ;
    # conservation des sessions terminées avant leur purge.
    session_idle_minutes: int = Field(default=480, ge=1)
    session_sensitive_idle_minutes: int = Field(default=120, ge=1)
    session_max_hours: int = Field(default=12, ge=1)
    # Appels de connexion par minute et par adresse, deux par connexion : 60 laisse entrer trente
    # personnes par minute dans un même bureau (porteur, 24/12/2026).
    login_calls_per_minute: int = Field(default=60, ge=2)
    session_retention_months: int = Field(default=12, ge=1)
    # Adresses IP et appareils de l'audit, hors de la chaîne (ADR-0010, SPEC §11.3).
    ip_retention_months: int = Field(default=12, ge=1)
    # Heure (UTC) du passage quotidien de la conservation par le worker (#49).
    retention_hour_utc: int = Field(default=2, ge=0, le=23)
    # Validité de la ré-authentification des actions sensibles (SPEC §7.2, ADR-0062).
    reauthentication_minutes: int = Field(default=15, ge=1)

    # Ancrage hors du serveur (ADR-0025) : bucket compatible S3 verrouillé, R2 en production
    # (juridiction UE, verrou posé chez Cloudflare), RustFS en local. Identifiants propres à ce
    # bucket. Sans adresse, aucun ancrage n'est envoyé (tests).
    anchor_s3_endpoint: str | None = None
    anchor_s3_region: str = "auto"
    anchor_s3_bucket: str = "jini-anchors"
    anchor_s3_access_key_id: str | None = None
    anchor_s3_secret_access_key: SecretStr | None = None
    # Rétention du verrou, posée par `storage-config` en local (SPEC §11.3 : 10 ans).
    anchor_retention_days: int = Field(default=3650, ge=1)
    # Fichiers et justificatifs (SPEC §4.7, #21) : bucket privé propre (R2 sur un serveur,
    # RustFS en local), taille maximale validée par le porteur le 15 novembre 2026 (20 Mo),
    # liens de téléchargement temporaires et à usage unique.
    files_s3_endpoint: str | None = None
    files_s3_region: str = "auto"
    files_s3_bucket: str = "jini-files"
    files_s3_access_key_id: str | None = None
    files_s3_secret_access_key: SecretStr | None = None
    file_max_mb: int = Field(default=20, ge=1, le=100)
    # Équipes et canaux créés par personne en 30 jours, fermés compris (porteur, 25/12/2026).
    messaging_teams_created: int = Field(default=20, ge=1, le=200)
    messaging_channels_created: int = Field(default=100, ge=1, le=1000)
    file_link_seconds: int = Field(default=60, ge=10, le=600)

    # Délai d'opposition des fondateurs sur un mouvement de capital validé (SPEC §5.2, D29 :
    # 7 jours, réglable par le Président, §7.2).
    capital_objection_days: int = Field(default=7, ge=1, le=60)
    # Nouveau délai quand une décision lève une opposition (porteur, 24/12/2026, ADR-0057).
    capital_lift_objection_days: int = Field(default=3, ge=1, le=60)
    # Seuil de double validation des dépenses en XAF (SPEC §7.2, ADR-0031) : au-dessus, seconde
    # validation. Vide = seconde validation pour toutes les dépenses.
    expense_double_validation_xaf: Decimal | None = Field(default=Decimal(1_000_000), ge=0)
    # Rappels de justificatif manquant (SPEC §7.2, ADR-0031), en jours après la saisie :
    # l'auteur d'abord, puis l'auteur et le valideur.
    expense_receipt_author_days: int = Field(default=3, ge=1, le=60)
    expense_receipt_validator_days: int = Field(default=7, ge=1, le=90)
    # Demandes de dépense (ADR-0066) : marge entre l'accordé et le réel, expiration sans paiement
    # (0 = jamais), part maximale d'un acompte.
    expense_request_margin_percent: int = Field(default=10, ge=0, le=50)
    expense_request_expiry_days: int = Field(default=90, ge=0, le=730)
    expense_request_deposit_max_percent: int = Field(default=50, ge=1, le=100)
    # Engagements récurrents (§6.D) : la dépense d'une échéance est créée tant de jours avant
    # (choix prudent en attendant le porteur, journal #83).
    commitment_lead_days: int = Field(default=15, ge=1, le=90)
    # Associé extérieur (RG-17, ADR-0032) : détail des dépenses approuvées au-dessus de ce montant.
    expense_shareholder_detail_xaf: Decimal = Field(default=Decimal(5_000_000), ge=0)
    # Signalements (§4.4, ADR-0032) : rappel, puis remontée au registre des décisions.
    report_reminder_days: int = Field(default=7, ge=1, le=60)
    report_escalation_days: int = Field(default=14, ge=2, le=90)
    # Délai pour signaler une erreur sur une ligne effective du capital (ADR-0032).
    capital_report_window_days: int = Field(default=30, ge=1, le=365)
    # Méthode d'intérêts d'un prêt : validée par le Président (porteur, 18/11/2026), réglable.
    loan_interest_needs_president: bool = True
    # Clôture calendaire (§4.5, D17) : le mois M est figé à la fin du mois M + ce délai.
    closing_lag_months: int = Field(default=1, ge=0, le=3)
    # Qui gère le patrimoine (§6.E) : réglage du Président (porteur, 18/11/2026).
    asset_managers: Literal["finance_president", "department_heads", "everyone_declares"] = (
        "finance_president"
    )
    # Notice d'information : adresse dédiée aux demandes d'accès et de rectification ; vide tant
    # que le Président ne l'a pas saisie (la notice affiche alors « adresse à définir »).
    privacy_contact_email: str | None = None
    # Identité de la société dans les documents remplis par Jini (réglages du Président).
    company_name: str = "TaxiPay SAS"
    company_address: str | None = None
    company_rccm: str | None = None
    # « Pas de paiement sans saisie » (SPEC lot 3) : une dépense ne se paie qu'avec un
    # justificatif joint. Désactivé par défaut ; le Président l'active dans Réglages.
    payment_requires_receipt: bool = False
    # Lien d'inscription d'une personne non listée (§3.4, #19) : durée de validité, en jours.
    signup_link_days: int = Field(default=7, ge=1, le=60)
    # Signature (§6.H) : code à usage unique des signataires externes, échéance maximale d'une
    # demande (réglages courants, porteur 18/11/2026 : « paramétrable »).
    signature_otp_minutes: int = Field(default=10, ge=2, le=60)
    signature_otp_attempts: int = Field(default=5, ge=1, le=10)
    signature_max_days: int = Field(default=90, ge=1, le=365)
    # Conversion en PDF des documents à signer (§6.H) : service interne Gotenberg ; vide : PDF
    # seulement.
    gotenberg_url: str | None = None
    # Relance des signataires, en jours avant l'échéance.
    signature_reminder_days: int = Field(default=2, ge=1, le=30)
    # Scellement des documents signés (§6.H, PAdES) : certificat et clé de l'entreprise (PEM),
    # secrets en variables d'environnement. Sans eux, en local et en CI, un certificat de test
    # éphémère ; sur un serveur, le scellement est refusé (le document reste signé, non scellé).
    signature_seal_cert_pem: SecretStr | None = None
    signature_seal_key_pem: SecretStr | None = None
    # Horodatage RFC 3161 par une autorité tierce (https) ; vide : sans horodatage tiers.
    signature_tsa_url: str | None = None
    # Coffre-fort (§6.F) : alerte avant l'échéance d'un document (choix prudent, journal #83).
    vault_expiry_alert_days: int = Field(default=30, ge=1, le=180)

    # Messagerie (§6.L, ADR-0053) : clés de chiffrement du contenu, « 1:secret,2:secret » (la plus
    # haute version chiffre, toutes déchiffrent). Les perdre rend tous les messages illisibles.
    message_keys: SecretStr | None = None
    # Notifications sur l'appareil (Web Push) : clé privée VAPID (P-256, base64url) ; vide :
    # aucune notification.
    push_vapid_private_key: SecretStr | None = None

    @field_validator("push_vapid_private_key", mode="before")
    @classmethod
    def _empty_means_absent(cls, value: object) -> object:
        """Compose transmet une chaîne vide quand la variable n'est pas définie."""
        return value or None

    # Heures (UTC) de l'ancrage et de la vérification quotidiens (RG-32, SPEC §10.4).
    anchoring_hour_utc: int = Field(default=1, ge=0, le=23)
    verification_hour_utc: int = Field(default=3, ge=0, le=23)

    # Comptes de test en local (porteur, 18/11/2026) : la passkey n'est plus exigée des rôles
    # sensibles, pour essayer chaque rôle avec mot de passe et code TOTP. Sans effet hors du
    # local ; refusé au démarrage sur un serveur.
    local_test_accounts: bool = False
    # Démo Render (branche test/render-demo seulement, jamais fusionnée) : les dix comptes
    # fictifs, passkey non exigée comme en local ; le second facteur TOTP reste obligatoire
    # (Zitadel, forceMfa). Sans effet en production ni hors d'une base « demo ».
    demo_accounts: bool = False

    @model_validator(mode="after")
    def _server_requirements(self) -> "Settings":
        """Sur un serveur, refuser au démarrage une configuration de mail non sûre."""
        if self.environment in ("staging", "production"):
            if self.local_test_accounts:
                raise ValueError("JINI_LOCAL_TEST_ACCOUNTS est interdit sur un serveur")
            if not self.oidc_issuer.startswith("https://"):
                raise ValueError("JINI_OIDC_ISSUER doit être en https sur un serveur")
            if self.mail_provider == "smtp":
                if self.smtp_host is None:
                    raise ValueError("JINI_SMTP_HOST est obligatoire avec le fournisseur SMTP")
                if self.smtp_security == "none":
                    raise ValueError("SMTP sans chiffrement interdit sur un serveur")
            elif self.resend_api_key is None:
                raise ValueError("JINI_RESEND_API_KEY est obligatoire avec Resend")
            if not self.app_url.startswith("https://"):
                raise ValueError("JINI_APP_URL doit être en https sur un serveur")
            if self.signature_tsa_url and not self.signature_tsa_url.startswith("https://"):
                raise ValueError("JINI_SIGNATURE_TSA_URL doit être en https sur un serveur")
        return self

    def passkeys_waived(self) -> bool:
        """Passkey non exigée : comptes de test en local, ou démo Render (base « demo »)."""
        if self.local_test_accounts and self.environment == "local":
            return True
        return (
            self.demo_accounts
            and self.environment != "production"
            and "demo" in self.db_name.lower()
        )

    def require_file_storage(self) -> None:
        """Sur un serveur, le bucket privé des fichiers (#21) est obligatoire, en https : l'API
        refuse de démarrer sans lui."""
        if self.environment in ("staging", "production") and (
            self.files_s3_endpoint is None or not self.files_s3_endpoint.startswith("https://")
        ):
            raise RuntimeError("JINI_FILES_S3_ENDPOINT (https) est obligatoire sur un serveur")

    def require_message_keys(self) -> None:
        """Sur un serveur, l'API refuse de démarrer sans vraies clés de messagerie."""
        raw = self.message_keys.get_secret_value() if self.message_keys else ""
        if self.environment in ("staging", "production") and (not raw or "changer-moi" in raw):
            raise RuntimeError("JINI_MESSAGE_KEYS est obligatoire sur un serveur")

    def require_anchor_storage(self) -> None:
        """Sur un serveur, l'ancrage hors du serveur est obligatoire (D13, ADR-0025) : le worker
        refuse de démarrer sans bucket en https."""
        if self.environment in ("staging", "production") and (
            self.anchor_s3_endpoint is None or not self.anchor_s3_endpoint.startswith("https://")
        ):
            raise RuntimeError("JINI_ANCHOR_S3_ENDPOINT (https) est obligatoire sur un serveur")

    def oidc_client_credentials(self) -> tuple[str, SecretStr]:
        """Identifiant et secret du client OIDC, lus au moment de l'usage (les fichiers sont
        écrits par la configuration de Zitadel, qui peut se terminer après le démarrage)."""
        client_id = self.oidc_client_id
        if client_id is None and self.oidc_client_id_file is not None:
            client_id = self.oidc_client_id_file.read_text(encoding="utf-8").strip()
        if not client_id or self.oidc_client_secret_file is None:
            raise RuntimeError("Client OIDC non configuré (JINI_OIDC_CLIENT_*)")
        secret = self.oidc_client_secret_file.read_text(encoding="utf-8").strip()
        if not secret:
            raise RuntimeError("Secret du client OIDC vide")
        return client_id, SecretStr(secret)

    def app_database_url(self) -> URL:
        return self._url(self.db_app_user, self.db_app_password)

    def migrator_database_url(self) -> URL:
        return self._url(self.db_migrator_user, self.db_migrator_password)

    def purge_database_url(self) -> URL:
        return self._url(self.db_purge_user, self.db_purge_password)

    def _url(self, user: str, password: SecretStr | None) -> URL:
        if password is None:
            raise RuntimeError(f"Mot de passe de base manquant pour le rôle {user}")
        return URL.create(
            "postgresql+psycopg",
            username=user,
            password=password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
            query={"sslmode": self.db_sslmode},
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
