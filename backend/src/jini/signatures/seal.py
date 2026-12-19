"""Scellement d'un PDF signé (SPEC §6.H) : signature PAdES de l'entreprise, horodatage RFC 3161.

Le document reçoit une signature PDF standard (PAdES, SHA-256), lisible par tout lecteur PDF :
toute modification ultérieure est détectée. Avec une autorité d'horodatage (`signature_tsa_url`),
la date est attestée par un tiers (PAdES B-T). Le certificat de l'entreprise vient de la
configuration (secret) ; en local et en CI seulement, un certificat de test éphémère est créé,
nommé comme tel, pour que rien ne passe pour un vrai scellement.
"""

import datetime as dt
from io import BytesIO

from asn1crypto import keys as asn1_keys
from asn1crypto import x509 as asn1_x509
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign import signers, timestamps
from pyhanko_certvalidator.registry import SimpleCertificateStore

from jini.config import Settings

TEST_NAME = "Jini - certificat de TEST, sans valeur"


class SealUnavailableError(RuntimeError):
    """Pas de certificat d'entreprise sur un serveur : le scellement est refusé."""


def readable(pdf: bytes) -> bool:
    """Le PDF s'ouvre (sinon il ne pourra pas être scellé) : vérifié à l'envoi."""
    try:
        PdfFileReader(BytesIO(pdf), strict=False).root  # noqa: B018 (lecture de la racine)
    except Exception:
        return False
    return True


def _test_identity() -> tuple[bytes, bytes]:
    key = ec.generate_private_key(ec.SECP384R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, TEST_NAME)])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    return (
        cert.public_bytes(serialization.Encoding.PEM),
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )


def _identity(settings: Settings) -> tuple[bytes, bytes]:
    if settings.signature_seal_cert_pem and settings.signature_seal_key_pem:
        return (
            settings.signature_seal_cert_pem.get_secret_value().encode(),
            settings.signature_seal_key_pem.get_secret_value().encode(),
        )
    if settings.environment in ("local", "ci"):
        return _test_identity()
    raise SealUnavailableError("Certificat de scellement absent")


def seal(pdf: bytes, settings: Settings, reason: str) -> bytes:
    cert_pem, key_pem = _identity(settings)
    cert = x509.load_pem_x509_certificate(cert_pem)
    key = serialization.load_pem_private_key(key_pem, password=None)
    signing_cert = asn1_x509.Certificate.load(cert.public_bytes(serialization.Encoding.DER))
    signing_key = asn1_keys.PrivateKeyInfo.load(
        key.private_bytes(
            serialization.Encoding.DER,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    signer = signers.SimpleSigner(
        signing_cert=signing_cert,
        signing_key=signing_key,
        cert_registry=SimpleCertificateStore.from_certs([signing_cert]),  # type: ignore[no-untyped-call]
    )
    metadata = signers.PdfSignatureMetadata(
        field_name="SceauJini",
        reason=reason,
        location="Jini",
        md_algorithm="sha256",
    )
    timestamper = (
        timestamps.HTTPTimeStamper(settings.signature_tsa_url)
        if settings.signature_tsa_url
        else None
    )
    writer = IncrementalPdfFileWriter(BytesIO(pdf), strict=False)
    out = signers.sign_pdf(writer, metadata, signer=signer, timestamper=timestamper)
    return bytes(out.getvalue())
