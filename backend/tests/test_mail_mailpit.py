"""Intégration : des mails envoyés par SMTP arrivent dans Mailpit (compose.test.yaml).

Sans Mailpit, les tests sont ignorés en local ; en CI, JINI_REQUIRE_MAILPIT=1 les rend obligatoires.
"""

import json
import os
import socket
import urllib.request
import uuid
from datetime import UTC, datetime

import pytest

from jini.config import Settings
from jini.mail import (
    AncrageIntegrite,
    Chaine,
    CheminJini,
    CodeVerification,
    CopieDocumentSigne,
    Empreinte,
    HorodatageUtc,
    NotificationAction,
    NumeroSequence,
    PieceJointe,
    SmtpEnvoi,
    TitreNotification,
    TypePieceJointe,
)

HOTE = os.environ.get("JINI_TEST_MAILPIT_HOST", "127.0.0.1")
PORT_SMTP = int(os.environ.get("JINI_TEST_MAILPIT_SMTP_PORT", "51025"))
PORT_API = int(os.environ.get("JINI_TEST_MAILPIT_API_PORT", "58025"))


def _mailpit_disponible() -> bool:
    try:
        with socket.create_connection((HOTE, PORT_SMTP), timeout=2):
            return True
    except OSError:
        return False


@pytest.fixture
def envoi_mailpit() -> SmtpEnvoi:
    if not _mailpit_disponible():
        if os.environ.get("JINI_REQUIRE_MAILPIT") == "1":
            pytest.fail("Mailpit obligatoire mais injoignable")
        pytest.skip("Mailpit injoignable")
    return SmtpEnvoi(
        Settings(
            smtp_host=HOTE,
            smtp_port=PORT_SMTP,
            smtp_securite="aucune",
            app_url="http://127.0.0.1:8080",
        )
    )


def _api(chemin: str) -> dict[str, object]:
    with urllib.request.urlopen(f"http://{HOTE}:{PORT_API}/api/v1/{chemin}", timeout=5) as reponse:
        resultat: dict[str, object] = json.load(reponse)
    return resultat


def _unique_recu(destinataire: str) -> dict[str, object]:
    resultat = _api(f"search?query={urllib.request.quote('to:' + destinataire)}")
    messages = resultat["messages"]
    assert isinstance(messages, list) and len(messages) == 1
    message: dict[str, object] = messages[0]
    return message


def _destinataire() -> str:
    # Destinataire unique pour retrouver ce message parmi d'autres.
    return f"essai-{uuid.uuid4().hex[:12]}@example.com"


def test_une_notification_arrive_dans_mailpit(envoi_mailpit: SmtpEnvoi) -> None:
    destinataire = _destinataire()

    envoi_mailpit.envoyer(
        (destinataire,), NotificationAction(TitreNotification.ESSAI, CheminJini("/a-faire"))
    )

    recu = _unique_recu(destinataire)
    assert recu["Subject"] == "Jini : Message d'essai de Jini"
    assert recu["From"] == {"Name": "", "Address": "noreply@taxipay-gabon.ga"}


def test_un_ancrage_arrive_avec_son_empreinte(envoi_mailpit: SmtpEnvoi) -> None:
    destinataire = _destinataire()
    empreinte = "0123456789abcdef" * 4

    envoi_mailpit.envoyer(
        (destinataire,),
        AncrageIntegrite(
            Chaine.AUDIT, NumeroSequence(7), Empreinte(empreinte), HorodatageUtc(datetime.now(UTC))
        ),
    )

    recu = _unique_recu(destinataire)
    detail = _api(f"message/{recu['ID']}")
    assert empreinte in str(detail["Text"])


def test_la_copie_signee_arrive_avec_ses_deux_pieces_jointes(envoi_mailpit: SmtpEnvoi) -> None:
    destinataire = _destinataire()
    pdf = b"%PDF-1.7\n%essai\n"

    envoi_mailpit.envoyer(
        (destinataire,),
        CopieDocumentSigne(
            PieceJointe("document-signe.pdf", TypePieceJointe.PDF, pdf),
            PieceJointe("certificat-de-preuve.pdf", TypePieceJointe.PDF, pdf),
            CodeVerification("7K3M-Q9ZT-4HXR-2WPN"),
            CheminJini("/verifier"),
        ),
    )

    recu = _unique_recu(destinataire)
    detail = _api(f"message/{recu['ID']}")
    pieces = detail["Attachments"]
    assert isinstance(pieces, list)
    assert sorted((p["FileName"], p["ContentType"]) for p in pieces) == [
        ("certificat-de-preuve.pdf", "application/pdf"),
        ("document-signe.pdf", "application/pdf"),
    ]
