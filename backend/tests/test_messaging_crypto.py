"""Messagerie : chiffrement du contenu et notifications sur l'appareil (ADR-0053)."""

import os
import uuid

import http_ece
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from joserfc import jwt
from joserfc.jwk import ECKey

from jini.config import Settings
from jini.messaging import push
from jini.messaging.cipher import Cipher, UnreadableContentError, parse_keys

OLD, NEW = "1:" + "a" * 32, "2:" + "b" * 32


def test_content_is_bound_to_its_message_and_random() -> None:
    cipher, one, two = Cipher(OLD), uuid.uuid4(), uuid.uuid4()
    sealed = cipher.encrypt("Réunion à 9 h".encode(), one)
    assert "Réunion".encode() not in sealed
    assert cipher.decrypt(sealed, one).decode() == "Réunion à 9 h"
    assert sealed != cipher.encrypt("Réunion à 9 h".encode(), one)
    # Recopié sur un autre message, ou altéré : illisible.
    with pytest.raises(UnreadableContentError):
        cipher.decrypt(sealed, two)
    with pytest.raises(UnreadableContentError):
        cipher.decrypt(sealed[:-1] + bytes([sealed[-1] ^ 1]), one)
    with pytest.raises(UnreadableContentError):
        cipher.decrypt(b"", one)


def test_a_new_key_encrypts_and_the_old_one_still_reads() -> None:
    identifier = uuid.uuid4()
    before = Cipher(OLD).encrypt(b"avant", identifier)
    both = Cipher(f"{OLD},{NEW}")
    assert both.decrypt(before, identifier) == b"avant"
    after = both.encrypt(b"apres", identifier)
    assert int.from_bytes(after[:2]) == 2
    with pytest.raises(UnreadableContentError):
        Cipher(OLD).decrypt(after, identifier)


def test_a_file_is_unreadable_without_its_own_key() -> None:
    cipher, identifier = Cipher(OLD), uuid.uuid4()
    sealed, key = cipher.encrypt_file(b"%PDF-contenu", identifier)
    assert b"%PDF" not in sealed
    assert cipher.decrypt_file(sealed, key, identifier) == b"%PDF-contenu"
    _, other = cipher.encrypt_file(b"autre", identifier)
    with pytest.raises(UnreadableContentError):
        cipher.decrypt_file(sealed, other, identifier)


@pytest.mark.parametrize("raw", ["", "secret", "1:court", "x:" + "a" * 32, f"{OLD},{OLD}"])
def test_bad_keys_are_refused(raw: str) -> None:
    with pytest.raises(ValueError, match="JINI_MESSAGE_KEYS"):
        parse_keys(raw)


@pytest.mark.parametrize(
    ("endpoint", "allowed"),
    [
        ("https://fcm.googleapis.com/fcm/send/abc", True),
        ("https://updates.push.services.mozilla.com/wpush/v2/abc", True),
        ("https://web.push.apple.com/abc", True),
        ("https://wns2-par02p.notify.windows.com/w/?token=abc", True),
        ("http://fcm.googleapis.com/fcm/send/abc", False),
        ("https://127.0.0.1/abc", False),
        ("https://api:8000/api/health", False),
        ("https://169.254.169.254/latest", False),
        ("https://fcm.googleapis.com.pirate.test/abc", False),
        ("https://pirate.test/fcm.googleapis.com", False),
        ("https://fcm.googleapis.com@pirate.test/abc", False),
        ("https://moi@fcm.googleapis.com/abc", False),
        ("https://fcm.googleapis.com:8443/abc", False),
        ("https://fcm.googleapis.com:abc/", False),
        ("file:///etc/passwd", False),
    ],
)
def test_only_known_push_services_are_called(endpoint: str, allowed: bool) -> None:
    assert push.allowed_endpoint(endpoint) is allowed


def _device() -> tuple[ec.EllipticCurvePrivateKey, bytes, bytes]:
    key = ec.generate_private_key(ec.SECP256R1())
    point = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return key, point, os.urandom(16)


def test_only_the_device_reads_the_notification() -> None:
    key, point, secret = _device()
    sealed = push.encrypt(b'{"title":"Awa"}', point, secret)
    assert b"Awa" not in sealed
    opened = http_ece.decrypt(sealed, private_key=key, auth_secret=secret, version="aes128gcm")
    assert opened == b'{"title":"Awa"}'
    assert push.valid_device_keys(point, secret)
    assert not push.valid_device_keys(point[:-1], secret)
    assert not push.valid_device_keys(b"\x04" + b"\x01" * 64, secret)
    assert not push.valid_device_keys(point, secret[:-1])


def test_the_sending_is_signed_for_one_service_only() -> None:
    raw = push.b64(
        ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32)
    )
    settings = Settings(push_vapid_private_key=raw, app_url="https://jini.test")  # type: ignore[arg-type]
    header = push.authorization(settings, "https://web.push.apple.com/abc")
    token = header.removeprefix("vapid t=").split(",")[0]
    public = push.public_key(settings)
    assert public is not None and header.endswith(f"k={public}")
    point = push.unb64(public)
    verifier = ECKey.import_key(
        {"kty": "EC", "crv": "P-256", "x": push.b64(point[1:33]), "y": push.b64(point[33:])}
    )
    claims = jwt.decode(token, verifier, algorithms=["ES256"]).claims
    assert claims["aud"] == "https://web.push.apple.com" and claims["sub"] == "https://jini.test"


def test_no_key_means_no_notification() -> None:
    assert push.public_key(Settings(push_vapid_private_key="")) is None  # type: ignore[arg-type]


@pytest.mark.parametrize("keys", [None, "1:changer-moi-cle-de-messagerie-locale-32"])
def test_a_server_refuses_to_start_without_real_keys(keys: str | None) -> None:
    server = Settings(message_keys=keys).model_copy(update={"environment": "production"})  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="JINI_MESSAGE_KEYS"):
        server.require_message_keys()


def test_preview_has_names_and_no_markup() -> None:
    awa = uuid.uuid4()
    text = f"**Bonjour** @{{{awa}}},\n- point *un*"
    assert push.plain(text, {awa: "Awa Ndong"}) == "Bonjour @Awa Ndong, - point un"
    assert len(push.plain("a" * 500, {})) == push.PREVIEW
