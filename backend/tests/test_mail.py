"""Envoi de mails : validation, gabarits sans donnée, configuration sûre sur un serveur."""

import pytest
from pydantic import ValidationError

from jini.config import Settings
from jini.mail import (
    JournalEnvoi,
    MemoireEnvoi,
    MessageMail,
    SmtpEnvoi,
    TitreNotification,
    fabriquer_envoi,
    notification,
)

DESTINATAIRE = ("associe@example.com",)


def test_notification_ne_contient_que_le_titre_et_le_lien() -> None:
    settings = Settings(app_url="https://app.example.com/")

    message = notification(settings, DESTINATAIRE, TitreNotification.ESSAI, "/a-faire")

    assert message.sujet == "Jini : Message d'essai de Jini"
    assert "https://app.example.com/a-faire" in message.texte
    assert "aucune donnée" in message.texte


@pytest.mark.parametrize(
    "chemin",
    [
        "https://site-pirate.example/vol",
        "//site-pirate.example/vol",
        "a-faire",
        "/a-faire\r\nBcc: pirate@example.com",
        "/chemin avec espace",
    ],
)
def test_notification_refuse_un_lien_hors_de_jini(chemin: str) -> None:
    with pytest.raises(ValueError, match="chemin interne"):
        notification(Settings(), DESTINATAIRE, TitreNotification.ESSAI, chemin)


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


def test_sans_smtp_en_local_les_mails_sont_seulement_journalises() -> None:
    assert isinstance(fabriquer_envoi(Settings()), JournalEnvoi)


def test_avec_smtp_l_envoi_passe_par_smtp() -> None:
    assert isinstance(fabriquer_envoi(Settings(smtp_host="mailpit")), SmtpEnvoi)


def test_l_envoi_en_memoire_conserve_les_messages() -> None:
    envoi = MemoireEnvoi()
    message = notification(Settings(), DESTINATAIRE, TitreNotification.ESSAI, "/")

    envoi.envoyer(message)

    assert envoi.envoyes == [message]


SERVEUR_SUR = {"smtp_host": "smtp.example.com", "app_url": "https://app.example.com"}


@pytest.mark.parametrize("environnement", ["staging", "production"])
@pytest.mark.parametrize(
    ("surcharge", "motif"),
    [
        ({"smtp_host": None}, "JINI_SMTP_HOST"),
        ({"smtp_securite": "aucune"}, "sans chiffrement"),
        ({"app_url": "http://app.example.com"}, "https"),
    ],
)
def test_configuration_de_mail_non_sure_refusee_sur_un_serveur(
    environnement: str, surcharge: dict[str, object], motif: str
) -> None:
    with pytest.raises(ValidationError, match=motif):
        Settings(environment=environnement, **{**SERVEUR_SUR, **surcharge})  # type: ignore[arg-type]


def test_configuration_de_mail_sure_acceptee_sur_un_serveur() -> None:
    Settings(environment="production", **SERVEUR_SUR)  # type: ignore[arg-type]
