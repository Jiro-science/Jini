"""Modèles de mail typés : la seule façon de composer un mail dans Jini.

Chaque modèle déclare ses variables avec un type de jini.mail.variables (format strict, validé)
ou une liste fermée (StrEnum). Aucun paramètre ne reçoit de texte libre : on ne peut pas glisser
par erreur un montant, un nom ou un salaire dans un mail (SPEC §4.10).

Ajouter un mail = ajouter un modèle ici (revu en PR), jamais construire un texte ailleurs.
"""

import typing
from dataclasses import dataclass, fields
from enum import StrEnum
from urllib.parse import urlencode

from jini.config import Settings
from jini.mail.message import MailMessage
from jini.mail.variables import (
    Attachment,
    ChainName,
    Digest,
    DurationMinutes,
    IdentityUserId,
    InvitationCode,
    JiniPath,
    OneTimeCode,
    RecoveryCode,
    SequenceNumber,
    UtcTimestamp,
    VerificationCode,
)

FOOTER = "Message automatique de Jini, merci de ne pas y répondre.\n"


class NotificationTitle(StrEnum):
    TEST = "Message d'essai de Jini"
    BOOTSTRAP_CONTESTED = "L'initialisation de Jini a été contestée"
    # Écart entre les chaînes et leurs ancrages (ADR-0025) : examen par deux fondateurs (§10.4).
    INTEGRITY_ALERT = "Alerte d'intégrité : un écart a été détecté dans Jini"
    # Personne d'éligible pour valider un mouvement de capital (§5.1) : blocage et alerte.
    CAPITAL_BLOCKED = "Un mouvement de capital est bloqué : personne ne peut le valider"
    # Signalement à traiter (§5.6) et lignes à vérifier (D20).
    REPORT_ASSIGNED = "Un signalement sur le capital vous est confié"
    CAPITAL_LINES_TO_VERIFY = "Des lignes du capital attendent votre vérification"
    # « À faire pour moi » (#22) : une tâche du capital vous attend.
    CAPITAL_TO_VALIDATE = "Un mouvement de capital attend votre validation"
    CAPITAL_OBJECTION_OPEN = "Un mouvement de capital validé est ouvert à l'opposition"
    # Dépenses (§5.3) : à valider, ou bloquée faute de valideur éligible.
    EXPENSE_TO_VALIDATE = "Une dépense attend votre validation"
    EXPENSE_BLOCKED = "Une dépense est bloquée : personne ne peut la valider"
    EXPENSE_RECEIPT_MISSING = "Un justificatif de dépense manque"
    # Paiement par la finance (§6.C) : à payer, ou bloqué faute de payeur éligible.
    EXPENSE_TO_PAY = "Une dépense approuvée attend son paiement"
    EXPENSE_PAYMENT_BLOCKED = "Une dépense approuvée est bloquée : personne ne peut la payer"
    # Dépense payée au mauvais montant (ADR-0055) : le Président valide la correction.
    EXPENSE_CORRECTION_TO_VALIDATE = "Une correction de dépense attend votre validation"
    # Moyen de remboursement modifié : l'employé et la finance sont prévenus (fraude au RIB).
    PAYOUT_CHANGED = "Un moyen de remboursement a été modifié dans Jini"
    # Demandes de dépense (ADR-0066) : ni montant, ni bénéficiaire, ni coordonnées.
    EXPENSE_REQUEST_TO_VALIDATE = "Une demande de dépense attend votre validation"
    EXPENSE_REQUEST_BLOCKED = "Une demande de dépense est bloquée : personne ne peut la valider"
    EXPENSE_REQUEST_APPROVED = "Votre demande de dépense est accordée"
    EXPENSE_REQUEST_REJECTED = "Votre demande de dépense est refusée"
    EXPENSE_REQUEST_EXPIRING = "Une demande de dépense accordée expire bientôt"
    EXPENSE_REQUEST_EXPIRED = "Une demande de dépense accordée a expiré"
    EXPENSE_ADVANCE_TO_PAY = "Une avance de frais est à verser"
    EXPENSE_ADVANCE_LATE = "Une avance de frais n'est pas encore versée"
    EXPENSE_ADVANCE_TO_CLOSE = "Une avance de frais est justifiée : solde à vérifier"
    # Bénéficiaire extérieur (RG-65) : vérifié avant le premier paiement et après tout changement.
    PAYEE_TO_VERIFY = "Un bénéficiaire extérieur est à vérifier"
    PAYEE_BLOCKED = "Un bénéficiaire extérieur est bloqué : personne ne peut le vérifier"
    PAYEE_CHANGED = "Les coordonnées de paiement d'un bénéficiaire ont changé"
    # Engagement récurrent (§6.D) : le référent confirme avant la date limite de résiliation.
    COMMITMENT_STILL_USEFUL = "Un engagement arrive à renouvellement : toujours utile ?"
    # Montant corrigé après coup (RG-15, #213) : ni le montant ni l'engagement dans le mail.
    COMMITMENT_EXPENSES_OUTDATED = "Des dépenses portent l'ancien montant d'un engagement"
    # Budget mensuel d'un pôle (§6.C) : 80 % atteints, puis dépassé.
    BUDGET_WARNING = "Un pôle approche de son budget du mois"
    BUDGET_OVER = "Un pôle a dépassé son budget du mois"
    # Signalement sans réponse (ADR-0032) : rappel à 7 jours, remontée à 14 jours.
    REPORT_REMINDER = "Un signalement attend une réponse"
    # Message signalé (§6.L, RG-41) : jamais le texte ni les personnes.
    MESSAGE_REPORTED = "Un message signalé attend votre lecture dans Jini"
    REPORT_ESCALATED = "Un signalement sans réponse est porté au registre des décisions"
    # Fiche de paie déposée (§6.J) : un lien vers Jini, jamais le montant ni la fiche.
    PAYSLIP_AVAILABLE = "Une fiche de paie est disponible dans Jini"
    MONTHLY_REPORT = "Le rapport mensuel de TaxiPay est disponible dans Jini"
    # Registre des décisions (§5.4, #18) : à confirmer, ou bloquée faute de personne éligible.
    DECISION_TO_CONFIRM = "Une décision inscrite au registre attend votre confirmation"
    DECISION_BLOCKED = "Une décision est bloquée : personne ne peut la confirmer"
    # Audit F3 : un employé inscrit par l'administrateur technique.
    EMPLOYEE_REGISTERED = "Un employé a été inscrit dans Jini"
    EMPLOYEE_MOVED = "L'administrateur technique a changé le pôle d'un employé"
    TECHNICAL_SETTING_CHANGED = "L'administrateur technique a changé un réglage technique"
    TEAM_ADMINISTERED = "L'administrateur technique a changé les membres de votre équipe"
    # Audit E4 : l'auteur se nomme lui-même, ou un rôle sensible change (porteur, 22/12/2026).
    DECISION_SENSITIVE = "Une décision du registre change un rôle sensible : à vérifier"
    # Coffre-fort (§6.F) : un document arrive à échéance, ou est échu.
    VAULT_EXPIRING = "Un document du coffre-fort arrive à échéance"
    VAULT_EXPIRED = "Un document du coffre-fort est arrivé à échéance"
    # Tâches sur un document (§6.H, #169) : à lire, relance, échéance passée (lien seulement).
    READING_REQUESTED = "Un document vous attend pour lecture dans Jini"
    READING_REMINDER = "Une lecture demandée dans Jini arrive à échéance"
    READING_OVERDUE = "Une lecture demandée dans Jini n'est pas faite à l'échéance"
    # Signature (§6.H) : à signer, refusée, terminée (lien seulement, jamais le document).
    SIGNATURE_TO_SIGN = "Un document vous attend pour signature dans Jini"
    SIGNATURE_DECLINED = "Une demande de signature a été refusée"
    SIGNATURE_COMPLETED = "Un document a été signé par tous ses signataires"
    SIGNATURE_REMINDER = "Rappel : un document attend une signature avant son échéance"
    SIGNATURE_EXPIRED = "Une demande de signature est arrivée à échéance sans être terminée"
    # Délai après la levée d'une opposition changé par le Président (RG-53) : le pourquoi est dans
    # Jini, jamais dans le mail (ADR-0008).
    LIFT_OBJECTION_CHANGED = "Le délai d'opposition après une levée a changé : voir le pourquoi"
    # Inscription (#19) : un compte attend une décision pour recevoir une qualité.
    SIGNUP_PENDING = "Une personne s'est inscrite et attend une décision"
    # Déblocage d'une personne (ADR-0052, #70) : tous les fondateurs sont prévenus (sans nom).
    FACTOR_RESET_DONE = "Les facteurs de connexion d'une personne ont été réinitialisés"


@dataclass(frozen=True)
class MailTemplate:
    """Base : vérifie à l'exécution que chaque variable a exactement le type déclaré."""

    def __post_init__(self) -> None:
        types = typing.get_type_hints(type(self))
        for field_name in fields(self):
            expected = types[field_name.name]
            if not isinstance(getattr(self, field_name.name), expected):
                raise ValueError(f"Variable « {field_name.name} » : {expected.__name__} attendu")

    def render(self, settings: Settings, recipients: tuple[str, ...]) -> MailMessage:
        raise NotImplementedError


def _link(settings: Settings, path: JiniPath) -> str:
    return settings.app_url.rstrip("/") + path.value


@dataclass(frozen=True)
class NotificationAction(MailTemplate):
    """Prévenir qu'une action attend dans Jini : titre générique et lien, aucune donnée."""

    title: NotificationTitle
    path: JiniPath

    def render(self, settings: Settings, recipients: tuple[str, ...]) -> MailMessage:
        text = (
            f"Bonjour,\n\n{self.title.value}.\n\n"
            f"Ouvrir dans Jini : {_link(settings, self.path)}\n\n"
            "Ce message ne contient aucune donnée : connectez-vous à Jini pour voir le détail.\n"
            f"{FOOTER}"
        )
        return MailMessage(recipients, f"Jini : {self.title.value}", text)


@dataclass(frozen=True)
class AccountInvitation(MailTemplate):
    """Invitation à activer son compte (initialisation, ADR-0022) : lien vers la page
    d'activation de Zitadel, construit depuis l'émetteur OIDC configuré (jamais une adresse
    reçue de l'extérieur). Aucun nom, aucune fonction dans le mail."""

    user: IdentityUserId
    code: InvitationCode

    def render(self, settings: Settings, recipients: tuple[str, ...]) -> MailMessage:
        query = urlencode({"userId": self.user.value, "code": self.code.value, "invite": "true"})
        link = f"{settings.oidc_issuer.rstrip('/')}/ui/v2/login/verify?{query}"
        text = (
            "Bonjour,\n\n"
            "Un compte Jini, l'outil interne de TaxiPay, a été créé pour vous.\n"
            f"Pour l'activer, ouvrez ce lien : {link}\n\n"
            "Sur la page qui s'ouvre, choisissez « Passkey » plutôt que « Mot de passe » :\n"
            "votre empreinte, votre visage ou le code de votre appareil suffiront ensuite pour\n"
            "vous connecter. Préférez la passkey de votre téléphone : si l'ordinateur affiche\n"
            "un QR code, scannez-le avec votre téléphone. N'enregistrez pas de passkey sur un\n"
            "ordinateur partagé.\n\n"
            "Si vous êtes fondateur, Président, à la finance ou administrateur technique, la\n"
            "passkey est obligatoire : Jini l'exigera avant d'ouvrir vos accès. Vous pouvez\n"
            "en ajouter d'autres sur vos autres appareils (ordinateur personnel, clé de\n"
            "sécurité) : si vous perdez le premier, elles vous permettront encore de vous\n"
            "connecter. Sans elles, il faudra un déblocage confirmé par deux personnes.\n\n"
            "Ce lien vous est personnel : ne le transférez à personne. Si vous n'attendiez pas\n"
            "ce message, ignorez-le.\n"
            f"{FOOTER}"
        )
        return MailMessage(recipients, "Jini : activez votre compte", text)


@dataclass(frozen=True)
class FactorRecovery(MailTemplate):
    """Après la réinitialisation de ses facteurs (ADR-0052) : lien vers la page de Zitadel pour
    choisir un nouveau mot de passe, construit depuis l'émetteur OIDC configuré. Aucun nom."""

    user: IdentityUserId
    code: RecoveryCode

    def render(self, settings: Settings, recipients: tuple[str, ...]) -> MailMessage:
        query = urlencode({"userId": self.user.value, "code": self.code.value})
        link = f"{settings.oidc_issuer.rstrip('/')}/ui/v2/login/password/set?{query}"
        text = (
            "Bonjour,\n\n"
            "Vos moyens de connexion à Jini ont été réinitialisés, après la vérification de\n"
            "votre identité. Vos sessions ouvertes ont été fermées.\n\n"
            f"Choisissez un nouveau mot de passe : {link}\n\n"
            "Connectez-vous ensuite à Jini, puis enregistrez une nouvelle passkey dans\n"
            "« Mon compte », de préférence sur votre téléphone. Pour un rôle sensible, vos accès\n"
            "s'ouvrent dès que la passkey est enregistrée.\n\n"
            "Ce lien vous est personnel : ne le transférez à personne. Si vous n'avez pas\n"
            "demandé cette réinitialisation, prévenez aussitôt le Président.\n"
            f"{FOOTER}"
        )
        return MailMessage(recipients, "Jini : vos moyens de connexion ont été réinitialisés", text)


@dataclass(frozen=True)
class IntegrityAnchor(MailTemplate):
    """Empreinte de tête d'une chaîne, envoyée aux fondateurs (D4, D13, SPEC §10.4)."""

    chain: ChainName
    sequence: SequenceNumber
    digest: Digest
    timestamp: UtcTimestamp

    def render(self, settings: Settings, recipients: tuple[str, ...]) -> MailMessage:
        text = (
            "Bonjour,\n\n"
            f"Ancrage d'intégrité de Jini, chaîne « {self.chain.value} » :\n"
            f"  date (UTC)  : {self.timestamp.text()}\n"
            f"  entrée n°   : {self.sequence.value}\n"
            f"  empreinte   : {self.digest.value}\n\n"
            "Conservez ce message : il permet de vérifier, hors du serveur, que l'historique de\n"
            "Jini n'a pas été modifié.\n"
            f"{FOOTER}"
        )
        subject = f"Jini : ancrage d'intégrité ({self.chain.value}, n° {self.sequence.value})"
        return MailMessage(recipients, subject, text)


@dataclass(frozen=True)
class ExternalSignatureCode(MailTemplate):
    """Code à usage unique d'un signataire externe (D8, D15, RG-20)."""

    code: OneTimeCode
    validity: DurationMinutes
    path: JiniPath

    def render(self, settings: Settings, recipients: tuple[str, ...]) -> MailMessage:
        text = (
            "Bonjour,\n\n"
            f"Votre code pour signer un document dans Jini : {self.code.value}\n"
            f"Il est valable {self.validity.value} minutes et ne sert qu'une fois.\n"
            f"Page de signature : {_link(settings, self.path)}\n\n"
            "Ne communiquez ce code à personne. Si vous n'attendiez pas ce message, ignorez-le.\n"
            f"{FOOTER}"
        )
        return MailMessage(recipients, "Jini : votre code de signature", text)


@dataclass(frozen=True)
class SignedDocumentCopy(MailTemplate):
    """Copie du PDF signé et du certificat de preuve, envoyée à chaque signataire (D15)."""

    document: Attachment
    certificate: Attachment
    verification: VerificationCode
    verification_path: JiniPath

    def render(self, settings: Settings, recipients: tuple[str, ...]) -> MailMessage:
        text = (
            "Bonjour,\n\n"
            "Vous trouverez en pièces jointes le document signé et son certificat de preuve.\n"
            f"Code de vérification : {self.verification.value}\n"
            f"Vérifier l'authenticité : {_link(settings, self.verification_path)}\n\n"
            f"{FOOTER}"
        )
        return MailMessage(
            recipients,
            "Jini : copie du document signé",
            text,
            attachments=(self.document, self.certificate),
        )
