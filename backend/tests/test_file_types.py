"""Type réel des fichiers et noms d'origine (SPEC §4.7, #21) : sans base."""

import file_samples as samples
import pytest
from fastapi import HTTPException

from jini.config import Settings
from jini.files.routes import clean_name
from jini.files.types import FileKind, detect


@pytest.mark.parametrize(("name", "sample"), samples.ALLOWED.items())
def test_allowed_types_are_detected(name: str, sample: tuple[bytes, str]) -> None:
    data, kind = sample
    assert detect(data) == FileKind(kind)


@pytest.mark.parametrize(
    "data",
    [
        samples.EXECUTABLE,
        samples.SVG,
        samples.HTML,
        samples.DOCM,
        samples.DOCX_WITH_MACRO,
        samples.PLAIN_ZIP,
        samples.FAKE_OFFICE,
        samples.TRUNCATED_ZIP,
        b"",
        b"GIF89a" + b"\x00" * 16,
        b"\x00\x00\x00\x18ftypisom" + b"\x00" * 16,  # vidéo MP4
    ],
    ids=[
        "executable",
        "svg",
        "html",
        "docm",
        "docx-a-macro",
        "zip",
        "faux-office",
        "zip-tronque",
        "vide",
        "gif",
        "mp4",
    ],
)
def test_other_contents_are_refused(data: bytes) -> None:
    assert detect(data) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("recu.pdf", ("recu.pdf", FileKind.PDF)),
        ("Re%C3%A7u%20mars.PDF", ("Reçu mars.PDF", FileKind.PDF)),
        ("..%2F..%2Fetc%2Fpasswd.pdf", ("passwd.pdf", FileKind.PDF)),
        ("C:%5Cdossier%5Cphoto.heic", ("photo.heic", FileKind.HEIC)),
        ("fac%0Ature%00.png", ("facture.png", FileKind.PNG)),
        ("x" * 300 + ".xlsx", ("x" * 155 + ".xlsx", FileKind.XLSX)),
    ],
    ids=["simple", "accents", "chemin", "chemin-windows", "controle", "trop-long"],
)
def test_names_are_cleaned(raw: str, expected: tuple[str, FileKind]) -> None:
    assert clean_name(raw) == expected


@pytest.mark.parametrize(
    "raw", [None, "", "programme.exe", "page.html", "image.svg", "sans-extension", ".pdf", " .pdf"]
)
def test_names_with_a_refused_type(raw: str | None) -> None:
    with pytest.raises(HTTPException):
        clean_name(raw)


@pytest.mark.parametrize("endpoint", [None, "http://storage:9000"])
def test_api_requires_https_file_storage_on_a_server(endpoint: str | None) -> None:
    settings = Settings(
        environment="production",
        smtp_host="smtp.example.com",
        app_url="https://app.example.com",
        oidc_issuer="https://auth.example.com",
        files_s3_endpoint=endpoint,
    )
    with pytest.raises(RuntimeError):
        settings.require_file_storage()


def test_file_storage_optional_locally() -> None:
    Settings(environment="local").require_file_storage()
