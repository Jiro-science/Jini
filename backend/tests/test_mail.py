"""Mails : modèles typés, variables au format strict, configuration sûre sur un serveur."""

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from pydantic import ValidationError

from jini.config import Settings
from jini.mail import (
    AncrageIntegrite,
    Chaine,
    CheminJini,
    CodeSignatureExterne,
    CodeUnique,
    CodeVerification,
    CopieDocumentSigne,
    DureeMinutes,
    Empreinte,
    HorodatageUtc,
    JournalEnvoi,
    MemoireEnvoi,
    MessageMail,
    NotificationAction,
    NumeroSequence,
    PieceJointe,
    SmtpEnvoi,
    TitreNotification,
    TypePieceJointe,
    fabriquer_envoi,
)
from jini.mail.variables import TAILLE_MAX_PIECE_JOINTE

DESTINATAIRE = ("associe@example.com",)
SETTINGS = Settings(app_url="https://app.example.com/")
EMPREINTE = "a" * 64
PDF = b"%PDF-1.7\n%essai\n"


def _envoyer(modele: Any) -> MessageMail:
    envoi = MemoireEnvoi(SETTINGS)
    envoi.envoyer(DESTINATAIRE, modele)
    return envoi.envoyes[0]


# --- Variables : chaque format mal formé est refusé ------------------------------------------


@pytest.mark.parametrize(
    "valeur", ["a" * 63, "a" * 65, "A" * 64, "g" * 64, " " + "a" * 63, "", "a" * 63 + "\n"]
)
def test_empreinte_mal_formee_refusee(valeur: str) -> None:
    with pytest.raises(ValueError, match="Empreinte"):
        Empreinte(valeur)


@pytest.mark.parametrize("valeur", ["12345", "1234567", "12a456", "", " 123456", "١٢٣٤٥٦"])
def test_code_unique_mal_forme_refuse(valeur: str) -> None:
    with pytest.raises(ValueError, match="Code à usage unique"):
        CodeUnique(valeur)


@pytest.mark.parametrize(
    "valeur",
    ["ABCD-EFGH-JKMN-PQR", "abcd-efgh-jkmn-pqrs", "ABCD-EFGH-JKMN-PQRI", "ABCDEFGHJKMNPQRS"],
)
def test_code_de_verification_mal_forme_refuse(valeur: str) -> None:
    with pytest.raises(ValueError, match="Code de vérification"):
        CodeVerification(valeur)


@pytest.mark.parametrize(
    "valeur",
    [
        "https://site-pirate.example/vol",
        "//site-pirate.example/vol",
        "a-faire",
        "/a-faire\r\nBcc: pirate@example.com",
        "/chemin avec espace",
        "/page?jeton=secret",
        "",
    ],
)
def test_chemin_hors_de_jini_refuse(valeur: str) -> None:
    with pytest.raises(ValueError, match="chemin interne"):
        CheminJini(valeur)


@pytest.mark.parametrize(
    "valeur",
    [datetime(2026, 11, 9, 8, 0), datetime(2026, 11, 9, 8, 0, tzinfo=timezone(timedelta(hours=1)))],
)
def test_horodatage_non_utc_refuse(valeur: datetime) -> None:
    with pytest.raises(ValueError, match="UTC"):
        HorodatageUtc(valeur)


@pytest.mark.parametrize("valeur", [-1, True, 1.5, "3"])
def test_numero_de_sequence_invalide_refuse(valeur: Any) -> None:
    with pytest.raises(ValueError, match="séquence"):
        NumeroSequence(valeur)


@pytest.mark.parametrize("valeur", [0, 61, True, "10"])
def test_duree_invalide_refusee(valeur: Any) -> None:
    with pytest.raises(ValueError, match="Durée"):
        DureeMinutes(valeur)


@pytest.mark.parametrize(
    ("nom", "type_", "contenu", "motif"),
    [
        ("document.pdf", TypePieceJointe.PDF, b"MZ\x90\x00executable", "ne correspond pas"),
        ("document.pdf", TypePieceJointe.PDF, b"", "Taille"),
        ("document.pdf", TypePieceJointe.PDF, b"%PDF-" + b"0" * TAILLE_MAX_PIECE_JOINTE, "Taille"),
        ("Contrat Signé.pdf", TypePieceJointe.PDF, PDF, "Nom"),
        ("document.exe", TypePieceJointe.PDF, PDF, "Nom"),
        ("../document.pdf", TypePieceJointe.PDF, PDF, "Nom"),
        ("document.pdf", "application/x-msdownload", PDF, "Type"),
    ],
)
def test_piece_jointe_invalide_refusee(nom: str, type_: Any, contenu: bytes, motif: str) -> None:
    with pytest.raises(ValueError, match=motif):
        PieceJointe(nom, type_, contenu)


# --- Modèles : seules des variables typées sont acceptées --------------------------------------


@pytest.mark.parametrize(
    "construire",
    [
        lambda: AncrageIntegrite(
            Chaine.AUDIT, NumeroSequence(1), EMPREINTE, HorodatageUtc(datetime.now(UTC))
        ),
        lambda: AncrageIntegrite(
            "journal d'audit",
            NumeroSequence(1),
            Empreinte(EMPREINTE),
            HorodatageUtc(datetime.now(UTC)),
        ),
        lambda: CodeSignatureExterne("123456", DureeMinutes(15), CheminJini("/signer")),
        lambda: NotificationAction("Votre salaire est de 900 000 XAF", CheminJini("/")),
        lambda: NotificationAction(TitreNotification.ESSAI, "/a-faire"),
    ],
)
def test_un_modele_refuse_une_variable_non_typee(construire: Any) -> None:
    with pytest.raises(ValueError, match="attendu"):
        construire()


def test_l_envoi_refuse_tout_ce_qui_n_est_pas_un_modele() -> None:
    message_libre = MessageMail(DESTINATAIRE, "Sujet libre", "Texte libre avec un salaire")

    with pytest.raises(TypeError, match="modèle"):
        MemoireEnvoi(SETTINGS).envoyer(DESTINATAIRE, message_libre)  # type: ignore[arg-type]


# --- Rendu des modèles -------------------------------------------------------------------------


def test_notification_ne_contient_que_le_titre_et_le_lien() -> None:
    message = _envoyer(NotificationAction(TitreNotification.ESSAI, CheminJini("/a-faire")))

    assert message.sujet == "Jini : Message d'essai de Jini"
    assert "https://app.example.com/a-faire" in message.texte
    assert "aucune donnée" in message.texte


def test_ancrage_contient_la_chaine_la_sequence_et_l_empreinte() -> None:
    instant = datetime(2026, 11, 9, 6, 0, 0, tzinfo=UTC)
    message = _envoyer(
        AncrageIntegrite(
            Chaine.AUDIT, NumeroSequence(42), Empreinte(EMPREINTE), HorodatageUtc(instant)
        )
    )

    assert message.sujet == "Jini : ancrage d'intégrité (journal d'audit, n° 42)"
    assert EMPREINTE in message.texte
    assert "2026-11-09T06:00:00Z" in message.texte


def test_code_de_signature_externe() -> None:
    message = _envoyer(
        CodeSignatureExterne(CodeUnique("042917"), DureeMinutes(15), CheminJini("/signer"))
    )

    assert "042917" in message.texte
    assert "15 minutes" in message.texte
    assert "https://app.example.com/signer" in message.texte


def test_copie_du_document_signe_joint_le_pdf_et_le_certificat() -> None:
    document = PieceJointe("document-signe.pdf", TypePieceJointe.PDF, PDF)
    certificat = PieceJointe("certificat-de-preuve.pdf", TypePieceJointe.PDF, PDF)
    message = _envoyer(
        CopieDocumentSigne(
            document, certificat, CodeVerification("7K3M-Q9ZT-4HXR-2WPN"), CheminJini("/verifier")
        )
    )

    assert message.pieces_jointes == (document, certificat)
    assert "7K3M-Q9ZT-4HXR-2WPN" in message.texte


# --- Message et en-têtes -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("destinataires", "sujet"),
    [
        ((), "Sujet"),
        (("pas-une-adresse",), "Sujet"),
        (("a@example.com\r\nBcc: pirate@example.com",), "Sujet"),
        (DESTINATAIRE, "Sujet\r\nBcc: pirate@example.com"),
        (DESTINATAIRE, ""),
        (DESTINATAIRE, "x" * 151),
    ],
)
def test_message_invalide_refuse(destinataires: tuple[str, ...], sujet: str) -> None:
    with pytest.raises(ValueError):
        MessageMail(destinataires=destinataires, sujet=sujet, texte="texte")


def test_destinataire_invalide_refuse_a_l_envoi() -> None:
    modele = NotificationAction(TitreNotification.ESSAI, CheminJini("/"))

    with pytest.raises(ValueError, match="destinataire"):
        MemoireEnvoi(SETTINGS).envoyer(("pas-une-adresse",), modele)


# --- Choix de l'implémentation et configuration ------------------------------------------------


def test_sans_smtp_en_local_les_mails_sont_seulement_journalises() -> None:
    assert isinstance(fabriquer_envoi(Settings()), JournalEnvoi)


def test_avec_smtp_l_envoi_passe_par_smtp() -> None:
    assert isinstance(fabriquer_envoi(Settings(smtp_host="mailpit")), SmtpEnvoi)


SERVEUR_SUR = {
    "smtp_host": "smtp.example.com",
    "app_url": "https://app.example.com",
    "oidc_issuer": "https://auth.example.com",
}


@pytest.mark.parametrize("environnement", ["staging", "production"])
@pytest.mark.parametrize(
    ("surcharge", "motif"),
    [
        ({"smtp_host": None}, "JINI_SMTP_HOST"),
        ({"smtp_securite": "aucune"}, "sans chiffrement"),
        ({"app_url": "http://app.example.com"}, "https"),
        ({"oidc_issuer": "http://auth.example.com"}, "JINI_OIDC_ISSUER"),
    ],
)
def test_configuration_de_mail_non_sure_refusee_sur_un_serveur(
    environnement: str, surcharge: dict[str, object], motif: str
) -> None:
    with pytest.raises(ValidationError, match=motif):
        Settings(environment=environnement, **{**SERVEUR_SUR, **surcharge})  # type: ignore[arg-type]


def test_configuration_de_mail_sure_acceptee_sur_un_serveur() -> None:
    Settings(environment="production", **SERVEUR_SUR)  # type: ignore[arg-type]
