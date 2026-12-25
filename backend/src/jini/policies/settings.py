"""Réglages courants (SPEC §7.2, RG-18) : catalogue, bornes et validation des valeurs.

Les valeurs par défaut viennent de la configuration (variables d'environnement) ; une valeur
saisie dans Jini par le Président, avec un pourquoi, la remplace. Les bornes sont celles de la
configuration. Interface pure ; tests/test_policies_settings.py en est la spécification.
"""

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class SettingKind(StrEnum):
    XAF = "xaf"  # montant entier en XAF
    DAYS = "days"
    MEGABYTES = "megabytes"
    YES_NO = "yes_no"  # 1 = oui, 0 = non
    MONTHS = "months"
    CHOICE = "choice"
    MINUTES = "minutes"
    # Texte court (raison sociale, siège, RCCM) ; `maximum` : longueur maximale.
    TEXT = "text"
    COUNT = "count"  # nombre entier (essais, personnes…)
    PERCENT = "percent"
    # Adresse mail (contact de la notice d'information) ; `maximum` : longueur maximale.
    EMAIL = "email"


@dataclass(frozen=True)
class Setting:
    key: str  # nom de l'attribut de configuration remplacé
    kind: SettingKind
    minimum: int
    maximum: int
    choices: tuple[str, ...] = ()


CATALOG: tuple[Setting, ...] = (
    Setting("expense_double_validation_xaf", SettingKind.XAF, 0, 10**15),
    Setting("expense_shareholder_detail_xaf", SettingKind.XAF, 0, 10**15),
    Setting("expense_receipt_author_days", SettingKind.DAYS, 1, 60),
    Setting("expense_receipt_validator_days", SettingKind.DAYS, 1, 90),
    # Demandes de dépense (ADR-0066) ; expiration : 0 = jamais.
    Setting("expense_request_margin_percent", SettingKind.PERCENT, 0, 50),
    Setting("expense_request_expiry_days", SettingKind.DAYS, 0, 730),
    Setting("expense_request_deposit_max_percent", SettingKind.PERCENT, 1, 100),
    Setting("commitment_lead_days", SettingKind.DAYS, 1, 90),
    Setting("report_reminder_days", SettingKind.DAYS, 1, 60),
    Setting("report_escalation_days", SettingKind.DAYS, 2, 90),
    # Délai d'opposition rouvert par la levée d'une opposition (§5.2, ADR-0057). Un jour au moins,
    # fixé ici : le Président, qui lève les oppositions, ne peut pas supprimer ce délai (RG-53).
    Setting("capital_lift_objection_days", SettingKind.DAYS, 1, 60),
    Setting("capital_report_window_days", SettingKind.DAYS, 1, 365),
    Setting("file_max_mb", SettingKind.MEGABYTES, 1, 100),
    # Messagerie (§6.L) : créations par personne en 30 jours, fermées comprises.
    Setting("messaging_teams_created", SettingKind.COUNT, 1, 200),
    Setting("messaging_channels_created", SettingKind.COUNT, 1, 1000),
    # Méthode d'intérêts d'un prêt : validation du Président exigée (porteur, 18/11/2026).
    Setting("loan_interest_needs_president", SettingKind.YES_NO, 0, 1),
    # Clôture calendaire (§4.5) : « fin du mois M+1 » par défaut.
    Setting("closing_lag_months", SettingKind.MONTHS, 0, 3),
    # Qui gère le patrimoine (porteur, 18/11/2026 : « paramétrable par le Président »).
    Setting(
        "asset_managers",
        SettingKind.CHOICE,
        0,
        0,
        ("finance_president", "department_heads", "everyone_declares"),
    ),
    # Notice d'information (§11.2) : adresse dédiée aux droits d'accès et de rectification
    # (porteur, 18/11/2026).
    Setting("privacy_contact_email", SettingKind.EMAIL, 6, 120),
    # Identité de la société, reprise dans les documents remplis par Jini (§6.H).
    Setting("company_name", SettingKind.TEXT, 2, 120),
    Setting("company_address", SettingKind.TEXT, 2, 120),
    Setting("company_rccm", SettingKind.TEXT, 2, 60),
    # « Pas de paiement sans saisie » (SPEC lot 3) : justificatif obligatoire avant paiement.
    Setting("payment_requires_receipt", SettingKind.YES_NO, 0, 1),
    # Lien d'inscription (§3.4, #19) : durée de validité.
    Setting("signup_link_days", SettingKind.DAYS, 1, 60),
    # Signature (§6.H) : code des signataires externes et échéance maximale d'une demande.
    Setting("signature_otp_minutes", SettingKind.MINUTES, 2, 60),
    Setting("signature_otp_attempts", SettingKind.COUNT, 1, 10),
    Setting("signature_max_days", SettingKind.DAYS, 1, 365),
    Setting("signature_reminder_days", SettingKind.DAYS, 1, 30),
    # Coffre-fort (§6.F) : délai d'alerte avant l'échéance d'un document.
    Setting("vault_expiry_alert_days", SettingKind.DAYS, 1, 180),
)
BY_KEY = {setting.key: setting for setting in CATALOG}
# Les seuls que l'administrateur technique change (ADR-0062) : aucun n'ouvre un droit ni ne touche
# à l'argent. Tous les autres restent au Président.
TECHNICAL: frozenset[str] = frozenset(
    {
        "file_max_mb",
        "signup_link_days",
        "messaging_teams_created",
        "messaging_channels_created",
    }
)
_INTEGER = re.compile(r"^\d{1,16}$")
_EMAIL = re.compile(
    r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}$"
)


def normalize(key: str, raw: str) -> str | None:
    """Valeur canonique (entier sans séparateur), ou None si hors catalogue ou hors bornes."""
    setting = BY_KEY.get(key)
    if setting is None:
        return None
    if setting.kind is SettingKind.CHOICE:
        value = raw.strip()
        return value if value in setting.choices else None
    if setting.kind is SettingKind.TEXT:
        value = " ".join(raw.split())
        printable = value.isprintable()
        return value if printable and setting.minimum <= len(value) <= setting.maximum else None
    if setting.kind is SettingKind.EMAIL:
        value = raw.strip().lower()
        fits = setting.minimum <= len(value) <= setting.maximum
        return value if fits and _EMAIL.match(value) else None
    value = "".join(raw.split())  # espaces, insécables compris
    if not _INTEGER.match(value):
        return None
    number = int(value)
    if not setting.minimum <= number <= setting.maximum:
        return None
    return str(number)


def typed(key: str, value: str) -> int | bool | Decimal | str:
    """Valeur au type de la configuration (Decimal, booléen ou entier)."""
    kind = BY_KEY[key].kind
    if kind is SettingKind.XAF:
        return Decimal(value)
    if kind in (SettingKind.CHOICE, SettingKind.EMAIL, SettingKind.TEXT):
        return value
    if kind is SettingKind.YES_NO:
        return value == "1"
    return int(value)


def consistent(values: dict[str, int | bool | Decimal | str | None]) -> str | None:
    """Règle croisée : la remontée d'un signalement vient après son rappel (ADR-0032)."""
    reminder = values.get("report_reminder_days")
    escalation = values.get("report_escalation_days")
    if isinstance(reminder, int) and isinstance(escalation, int) and escalation <= reminder:
        return "La remontée doit venir après le rappel"
    author = values.get("expense_receipt_author_days")
    validator = values.get("expense_receipt_validator_days")
    if isinstance(author, int) and isinstance(validator, int) and validator <= author:
        return "Le rappel au valideur doit venir après celui de l'auteur"
    return None
