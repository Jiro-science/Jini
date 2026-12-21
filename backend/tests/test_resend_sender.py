"""Tests du fournisseur Resend sans appel réseau réel."""

import httpx2 as httpx

from jini.config import Settings
from jini.mail import (
    JiniPath,
    MailSendError,
    NotificationAction,
    NotificationTitle,
    ResendSender,
)

RECIPIENTS = ("associe@example.com",)


def test_resend_sender_posts_typed_message_to_https_api() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("Authorization")
        captured["body"] = request.read().decode("utf-8")
        return httpx.Response(200, json={"id": "email-test"})

    settings = Settings(
        mail_provider="resend",
        mail_from="alertes@taxipay-gabon.ga",
        resend_api_key="test-key",
        app_url="https://app.example.com",
    )
    sender = ResendSender(settings, transport=httpx.MockTransport(handler))
    sender.send(
        RECIPIENTS,
        NotificationAction(NotificationTitle.TEST, JiniPath("/a-faire")),
    )

    assert captured["url"] == "https://api.resend.com/emails"
    assert captured["authorization"] == "Bearer test-key"
    assert '"from":"alertes@taxipay-gabon.ga"' in str(captured["body"])
    assert '"to":["associe@example.com"]' in str(captured["body"])


def test_resend_sender_wraps_http_errors() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"message": "rate limited"})

    settings = Settings(mail_provider="resend", resend_api_key="test-key")
    sender = ResendSender(settings, transport=httpx.MockTransport(handler))

    try:
        sender.send(
            RECIPIENTS,
            NotificationAction(NotificationTitle.TEST, JiniPath("/")),
        )
    except MailSendError:
        pass
    else:
        raise AssertionError("MailSendError attendu")
