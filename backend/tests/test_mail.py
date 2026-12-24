"""Mails : modèles typés, variables au format strict, configuration sûre sur un serveur."""

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import httpx2 as httpx
import pytest
from pydantic import ValidationError

from jini.config import Settings
from jini.mail import (
    AccountInvitation,
    Attachment,
    AttachmentType,
    ChainName,
    Digest,
    DurationMinutes,
    ExternalSignatureCode,
    IdentityUserId,
    IntegrityAnchor,
    InvitationCode,
    JiniPath,
    LogSender,
    MailMessage,
    MailSendError,
    MemorySender,
    NotificationAction,
    NotificationTitle,
    OneTimeCode,
    ResendSender,
    SequenceNumber,
    SignedDocumentCopy,
    SmtpSender,
    UtcTimestamp,
    VerificationCode,
    make_sender,
)
from jini.mail.sender import SkipReservedDomains
from jini.mail.variables import MAX_ATTACHMENT_SIZE

RECIPIENT = ("associe@example.com",)
SETTINGS = Settings(app_url="https://app.example.com/")
DIGEST = "a" * 64
PDF = b"%PDF-1.7\n%essai\n"


def _send(template: Any) -> MailMessage:
    sender = MemorySender(SETTINGS)
    sender.send(RECIPIENT, template)
    return sender.sent[0]


# --- Variables : chaque format mal formé est refusé ------------------------------------------


@pytest.mark.parametrize(
    "value", ["a" * 63, "a" * 65, "A" * 64, "g" * 64, " " + "a" * 63, "", "a" * 63 + "\n"]
)
def test_malformed_digest_refused(value: str) -> None:
    with pytest.raises(ValueError):
        Digest(value)


@pytest.mark.parametrize("value", ["12345", "1234567", "12a456", "", " 123456", "١٢٣٤٥٦"])
def test_malformed_one_time_code_refused(value: str) -> None:
    with pytest.raises(ValueError):
        OneTimeCode(value)


@pytest.mark.parametrize(
    "value",
    ["ABCD-EFGH-JKMN-PQR", "abcd-efgh-jkmn-pqrs", "ABCD-EFGH-JKMN-PQRI", "ABCDEFGHJKMNPQRS"],
)
def test_malformed_verification_code_refused(value: str) -> None:
    with pytest.raises(ValueError):
        VerificationCode(value)


@pytest.mark.parametrize(
    "value",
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
def test_path_outside_jini_refused(value: str) -> None:
    with pytest.raises(ValueError):
        JiniPath(value)


@pytest.mark.parametrize(
    "value",
    [datetime(2026, 11, 9, 8, 0), datetime(2026, 11, 9, 8, 0, tzinfo=timezone(timedelta(hours=1)))],
)
def test_non_utc_timestamp_refused(value: datetime) -> None:
    with pytest.raises(ValueError):
        UtcTimestamp(value)


@pytest.mark.parametrize("value", [-1, True, 1.5, "3"])
def test_invalid_sequence_number_refused(value: Any) -> None:
    with pytest.raises(ValueError):
        SequenceNumber(value)


@pytest.mark.parametrize("value", [0, 61, True, "10"])
def test_invalid_duration_refused(value: Any) -> None:
    with pytest.raises(ValueError):
        DurationMinutes(value)


@pytest.mark.parametrize(
    ("name", "type_", "content"),
    [
        ("document.pdf", AttachmentType.PDF, b"MZ\x90\x00executable"),
        ("document.pdf", AttachmentType.PDF, b""),
        ("document.pdf", AttachmentType.PDF, b"%PDF-" + b"0" * MAX_ATTACHMENT_SIZE),
        ("Contrat Signé.pdf", AttachmentType.PDF, PDF),
        ("document.exe", AttachmentType.PDF, PDF),
        ("../document.pdf", AttachmentType.PDF, PDF),
        ("document.pdf", "application/x-msdownload", PDF),
    ],
)
def test_invalid_attachment_refused(name: str, type_: Any, content: bytes) -> None:
    with pytest.raises(ValueError):
        Attachment(name, type_, content)


# --- Modèles : seules des variables typées sont acceptées --------------------------------------


@pytest.mark.parametrize(
    "build",
    [
        lambda: IntegrityAnchor(
            ChainName.AUDIT, SequenceNumber(1), DIGEST, UtcTimestamp(datetime.now(UTC))
        ),
        lambda: IntegrityAnchor(
            "journal d'audit",
            SequenceNumber(1),
            Digest(DIGEST),
            UtcTimestamp(datetime.now(UTC)),
        ),
        lambda: ExternalSignatureCode("123456", DurationMinutes(15), JiniPath("/signer")),
        lambda: NotificationAction("Votre salaire est de 900 000 XAF", JiniPath("/")),
        lambda: NotificationAction(NotificationTitle.TEST, "/a-faire"),
    ],
)
def test_template_refuses_untyped_variable(build: Any) -> None:
    with pytest.raises(ValueError):
        build()


def test_sender_refuses_anything_but_a_template() -> None:
    free_text_message = MailMessage(RECIPIENT, "Sujet libre", "Texte libre avec un salaire")

    with pytest.raises(TypeError):
        MemorySender(SETTINGS).send(RECIPIENT, free_text_message)  # type: ignore[arg-type]


# --- Rendu des modèles -------------------------------------------------------------------------


def test_notification_contains_only_title_and_link() -> None:
    message = _send(NotificationAction(NotificationTitle.TEST, JiniPath("/a-faire")))

    assert message.subject == "Jini : Message d'essai de Jini"
    assert "https://app.example.com/a-faire" in message.text
    assert "aucune donnée" in message.text


def test_anchor_contains_chain_sequence_and_digest() -> None:
    instant = datetime(2026, 11, 9, 6, 0, 0, tzinfo=UTC)
    message = _send(
        IntegrityAnchor(ChainName.AUDIT, SequenceNumber(42), Digest(DIGEST), UtcTimestamp(instant))
    )

    assert message.subject == "Jini : ancrage d'intégrité (journal d'audit, n° 42)"
    assert DIGEST in message.text
    assert "2026-11-09T06:00:00Z" in message.text


@pytest.mark.parametrize("value", ["12345", "1" * 33, "12a456", "", "123456\n", "awa@example.org"])
def test_malformed_identity_user_id_refused(value: str) -> None:
    with pytest.raises(ValueError):
        IdentityUserId(value)


@pytest.mark.parametrize("value", ["ABC12", "A" * 13, "abc123", "ABC 12", "ABC12\n", ""])
def test_malformed_invitation_code_refused(value: str) -> None:
    with pytest.raises(ValueError):
        InvitationCode(value)


def test_account_invitation_links_to_identity_provider_only() -> None:
    settings = Settings(app_url="https://app.example.com", oidc_issuer="https://auth.example.com/")
    sender = MemorySender(settings)
    sender.send(
        RECIPIENT, AccountInvitation(IdentityUserId("399738481653317636"), InvitationCode("B3CK0A"))
    )
    message = sender.sent[0]

    assert message.subject == "Jini : activez votre compte"
    assert (
        "https://auth.example.com/ui/v2/login/verify?userId=399738481653317636&code=B3CK0A&invite=true"
        in message.text
    )
    assert "passkey" in message.text
    # Passkey proposée en premier (ADR-0014, ADR-0023) : le mail guide vers elle.
    assert "« Passkey »" in message.text
    # Une passkey obligatoire pour un rôle sensible, d'autres appareils au choix (ADR-0050).
    assert "la\npasskey est obligatoire" in message.text
    # Secours de tous tant que les codes de secours sont reportés (ADR-0014, #75).
    assert "déblocage confirmé par deux" in message.text


def test_account_invitation_refuses_untyped_variables() -> None:
    with pytest.raises(ValueError):
        AccountInvitation("399738481653317636", InvitationCode("B3CK0A"))  # type: ignore[arg-type]


def test_external_signature_code() -> None:
    message = _send(
        ExternalSignatureCode(OneTimeCode("042917"), DurationMinutes(15), JiniPath("/signer"))
    )

    assert "042917" in message.text
    assert "15 minutes" in message.text
    assert "https://app.example.com/signer" in message.text


def test_signed_document_copy_attaches_pdf_and_certificate() -> None:
    document = Attachment("document-signe.pdf", AttachmentType.PDF, PDF)
    certificate = Attachment("certificat-de-preuve.pdf", AttachmentType.PDF, PDF)
    message = _send(
        SignedDocumentCopy(
            document, certificate, VerificationCode("7K3M-Q9ZT-4HXR-2WPN"), JiniPath("/verifier")
        )
    )

    assert message.attachments == (document, certificate)
    assert "7K3M-Q9ZT-4HXR-2WPN" in message.text


# --- Message et en-têtes -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("recipients", "subject"),
    [
        ((), "Sujet"),
        (("pas-une-adresse",), "Sujet"),
        (("a@example.com\r\nBcc: pirate@example.com",), "Sujet"),
        (RECIPIENT, "Sujet\r\nBcc: pirate@example.com"),
        (RECIPIENT, ""),
        (RECIPIENT, "x" * 151),
    ],
)
def test_invalid_message_refused(recipients: tuple[str, ...], subject: str) -> None:
    with pytest.raises(ValueError):
        MailMessage(recipients=recipients, subject=subject, text="text")


def test_invalid_recipient_refused_on_send() -> None:
    template = NotificationAction(NotificationTitle.TEST, JiniPath("/"))

    with pytest.raises(ValueError):
        MemorySender(SETTINGS).send(("pas-une-adresse",), template)


# --- Choix de l'implémentation et configuration ------------------------------------------------


def test_resend_sender_uses_https_api_without_exposing_secret() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("Authorization")
        captured["payload"] = __import__("json").loads(request.content)
        return httpx.Response(200, json={"id": "test-email-id"})

    settings = Settings(
        mail_provider="resend",
        mail_from="alertes@taxipay-gabon.ga",
        resend_api_key="re_test_secret",
        app_url="https://app.example.com",
    )
    sender = ResendSender(settings, transport=httpx.MockTransport(handler))
    sender.send(RECIPIENT, NotificationAction(NotificationTitle.TEST, JiniPath("/a-faire")))

    assert captured["url"] == "https://api.resend.com/emails"
    assert captured["authorization"] == "Bearer re_test_secret"
    assert captured["payload"]["from"] == "alertes@taxipay-gabon.ga"
    assert captured["payload"]["to"] == list(RECIPIENT)
    assert captured["payload"]["subject"] == "Jini : Message d'essai de Jini"


def test_resend_sender_converts_http_failure_to_mail_send_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"message": "rate limited"})

    settings = Settings(mail_provider="resend", resend_api_key="re_test_secret")
    sender = ResendSender(settings, transport=httpx.MockTransport(handler))

    with pytest.raises(MailSendError):
        sender.send(RECIPIENT, NotificationAction(NotificationTitle.TEST, JiniPath("/")))


def test_make_sender_selects_resend_explicitly() -> None:
    settings = Settings(mail_provider="resend", resend_api_key="re_test_secret")
    assert isinstance(make_sender(settings).provider, ResendSender)


def test_without_smtp_locally_mails_are_only_logged() -> None:
    assert isinstance(make_sender(Settings()).provider, LogSender)


def test_with_smtp_sending_goes_through_smtp() -> None:
    assert isinstance(make_sender(Settings(smtp_host="mailpit")).provider, SmtpSender)


SAFE_SERVER = {
    "smtp_host": "smtp.example.com",
    "app_url": "https://app.example.com",
    "oidc_issuer": "https://auth.example.com",
}


@pytest.mark.parametrize("environment", ["staging", "production"])
@pytest.mark.parametrize(
    "override",
    [
        {"smtp_host": None},
        {"smtp_security": "none"},
        {"app_url": "http://app.example.com"},
        {"oidc_issuer": "http://auth.example.com"},
    ],
)
def test_unsafe_mail_config_refused_on_server(
    environment: str, override: dict[str, object]
) -> None:
    with pytest.raises(ValidationError):
        Settings(environment=environment, **{**SAFE_SERVER, **override})  # type: ignore[arg-type]


def test_safe_mail_config_accepted_on_server() -> None:
    Settings(environment="production", **SAFE_SERVER)  # type: ignore[arg-type]


def test_reserved_domains_receive_nothing_and_cost_nothing() -> None:
    """Démo Render : les comptes fictifs ont une adresse d'un domaine réservé (RFC 2606)."""
    memory = MemorySender(SETTINGS)
    sender = SkipReservedDomains(memory)
    template = NotificationAction(NotificationTitle.TEST, JiniPath("/"))

    sender.send(("finance@demo.example.com", "x@exemple.invalid"), template)
    assert memory.sent == []

    sender.send(("president@demo.example.com", "porteur@taxipay-gabon.ga"), template)
    sender.send(("salarie@jini.localhost",), template)  # local : Mailpit reçoit toujours
    assert [m.recipients for m in memory.sent] == [
        ("porteur@taxipay-gabon.ga",),
        ("salarie@jini.localhost",),
    ]
