"""Intégration : un mail envoyé par SMTP arrive dans Mailpit (Docker Compose, compose.test.yaml).

Sans Mailpit, le test est ignoré en local ; en CI, JINI_REQUIRE_MAILPIT=1 le rend obligatoire.
"""

import json
import os
import socket
import urllib.request
import uuid

import pytest

from jini.config import Settings
from jini.mail import SmtpEnvoi, TitreNotification, notification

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
    return SmtpEnvoi(Settings(smtp_host=HOTE, smtp_port=PORT_SMTP, smtp_securite="aucune"))


def _rechercher(requete: str) -> list[dict[str, object]]:
    url = f"http://{HOTE}:{PORT_API}/api/v1/search?query={urllib.request.quote(requete)}"
    with urllib.request.urlopen(url, timeout=5) as reponse:
        messages: list[dict[str, object]] = json.load(reponse)["messages"]
    return messages


def test_un_mail_envoye_arrive_dans_mailpit(envoi_mailpit: SmtpEnvoi) -> None:
    # Destinataire unique pour retrouver ce message parmi d'autres.
    destinataire = f"essai-{uuid.uuid4().hex[:12]}@example.com"
    message = notification(
        Settings(app_url="http://127.0.0.1:8080"),
        (destinataire,),
        TitreNotification.ESSAI,
        "/a-faire",
    )

    envoi_mailpit.envoyer(message)

    recus = _rechercher(f"to:{destinataire}")
    assert len(recus) == 1
    assert recus[0]["Subject"] == "Jini : Message d'essai de Jini"
    assert recus[0]["From"] == {"Name": "", "Address": "noreply@taxipay-gabon.ga"}
