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
    Attachment,
    AttachmentType,
    ChainName,
    Digest,
    IntegrityAnchor,
    JiniPath,
    NotificationAction,
    NotificationTitle,
    SequenceNumber,
    SignedDocumentCopy,
    SmtpSender,
    UtcTimestamp,
    VerificationCode,
)

HOST = os.environ.get("JINI_TEST_MAILPIT_HOST", "127.0.0.1")
PORT_SMTP = int(os.environ.get("JINI_TEST_MAILPIT_SMTP_PORT", "51025"))
PORT_API = int(os.environ.get("JINI_TEST_MAILPIT_API_PORT", "58025"))


def _mailpit_available() -> bool:
    try:
        with socket.create_connection((HOST, PORT_SMTP), timeout=2):
            return True
    except OSError:
        return False


@pytest.fixture
def mailpit_sender() -> SmtpSender:
    if not _mailpit_available():
        if os.environ.get("JINI_REQUIRE_MAILPIT") == "1":
            pytest.fail("Mailpit obligatoire mais injoignable")
        pytest.skip("Mailpit injoignable")
    return SmtpSender(
        Settings(
            smtp_host=HOST,
            smtp_port=PORT_SMTP,
            smtp_security="none",
            app_url="http://127.0.0.1:8080",
        )
    )


def _api(path: str) -> dict[str, object]:
    with urllib.request.urlopen(f"http://{HOST}:{PORT_API}/api/v1/{path}", timeout=5) as response:
        result: dict[str, object] = json.load(response)
    return result


def _single_received(recipient: str) -> dict[str, object]:
    result = _api(f"search?query={urllib.request.quote('to:' + recipient)}")
    messages = result["messages"]
    assert isinstance(messages, list) and len(messages) == 1
    message: dict[str, object] = messages[0]
    return message


def _recipient() -> str:
    # Destinataire unique pour retrouver ce message parmi d'autres.
    return f"essai-{uuid.uuid4().hex[:12]}@example.com"


def test_notification_arrives_in_mailpit(mailpit_sender: SmtpSender) -> None:
    recipient = _recipient()

    mailpit_sender.send(
        (recipient,), NotificationAction(NotificationTitle.TEST, JiniPath("/a-faire"))
    )

    received = _single_received(recipient)
    assert received["Subject"] == "Jini : Message d'essai de Jini"
    assert received["From"] == {"Name": "", "Address": "noreply@taxipay-gabon.ga"}


def test_anchor_arrives_with_its_digest(mailpit_sender: SmtpSender) -> None:
    recipient = _recipient()
    digest = "0123456789abcdef" * 4

    mailpit_sender.send(
        (recipient,),
        IntegrityAnchor(
            ChainName.AUDIT, SequenceNumber(7), Digest(digest), UtcTimestamp(datetime.now(UTC))
        ),
    )

    received = _single_received(recipient)
    detail = _api(f"message/{received['ID']}")
    assert digest in str(detail["Text"])


def test_signed_copy_arrives_with_both_attachments(mailpit_sender: SmtpSender) -> None:
    recipient = _recipient()
    pdf = b"%PDF-1.7\n%essai\n"

    mailpit_sender.send(
        (recipient,),
        SignedDocumentCopy(
            Attachment("document-signe.pdf", AttachmentType.PDF, pdf),
            Attachment("certificat-de-preuve.pdf", AttachmentType.PDF, pdf),
            VerificationCode("7K3M-Q9ZT-4HXR-2WPN"),
            JiniPath("/verifier"),
        ),
    )

    received = _single_received(recipient)
    detail = _api(f"message/{received['ID']}")
    attachments = detail["Attachments"]
    assert isinstance(attachments, list)
    assert sorted((p["FileName"], p["ContentType"]) for p in attachments) == [
        ("certificat-de-preuve.pdf", "application/pdf"),
        ("document-signe.pdf", "application/pdf"),
    ]
