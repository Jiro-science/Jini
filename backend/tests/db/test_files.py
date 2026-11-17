"""Justificatifs : téléversement, périmètre, liens temporaires et audit (SPEC §4.7, RG-19, #21).

Passe d'attaque comprise : fichiers piégés (extension trompeuse, type interdit, trop gros, macro),
nom avec chemin, accès au fichier d'une autre personne, jeton réutilisé, expiré ou volé, contenu
altéré dans le stockage. Stockage en mémoire ; vraie base.
"""

from typing import Any
from urllib.parse import quote

import file_samples as samples
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from jini.config import Settings
from jini.files.storage import MemoryFileStore

from .fake_oidc_provider import FakeOidcProvider
from .login_support import Clock, _signed_in

PASSKEY = {"amr": ["user", "mfa"]}


@pytest.fixture
def store(application: Any, settings: Settings) -> MemoryFileStore:
    memory = MemoryFileStore()
    application.state.file_store = memory
    return memory


@pytest.fixture
def clean_files(migrator_engine: Engine, migrated_db: None) -> Any:
    yield
    with migrator_engine.begin() as c:
        c.execute(text("DELETE FROM jini.file_links"))
        c.execute(text("DELETE FROM jini.files"))


def _code(response: Any) -> str | None:
    detail = response.json().get("detail")
    return detail.get("code") if isinstance(detail, dict) else None


def _upload(client: TestClient, csrf: str, name: str, data: bytes) -> Any:
    return client.post(
        "/api/files",
        content=data,
        headers={
            "X-CSRF-Token": csrf,
            "X-File-Name": quote(name),
            "Content-Type": "application/octet-stream",
        },
    )


def _link(client: TestClient, csrf: str, file_id: str) -> Any:
    return client.post(f"/api/files/{file_id}/link", headers={"X-CSRF-Token": csrf})


def _audit(engine: Engine, action: str, file_id: str) -> list[Any]:
    with engine.connect() as c:
        return c.execute(
            text(
                "SELECT after FROM jini.audit_events WHERE action = :a AND resource_id = :r "
                "ORDER BY sequence"
            ),
            {"a": action, "r": file_id},
        ).all()


def test_routes_refuse_unauthenticated_access(client: TestClient) -> None:
    assert client.post("/api/files", content=samples.PDF).status_code == 401
    assert client.get("/api/files").status_code == 401
    file_id = "00000000-0000-0000-0000-000000000001"
    assert client.post(f"/api/files/{file_id}/link").status_code == 401
    assert client.get("/api/files/download/jeton").status_code == 401


@pytest.mark.parametrize(("name", "sample"), samples.ALLOWED.items())
def test_upload_of_each_allowed_type(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Any,
    store: MemoryFileStore,
    clean_files: None,
    app_engine: Engine,
    name: str,
    sample: tuple[bytes, str],
) -> None:
    data, kind = sample
    csrf = _signed_in(client, idp, create_user(), claims=PASSKEY)

    response = _upload(client, csrf, name, data)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["kind"] == kind and body["name"] == name and body["size_bytes"] == len(data)
    # Nom régénéré pour le stockage : rien du nom d'origine dans la clé.
    [key] = store.objects
    assert name.rsplit(".", 1)[0] not in key and store.objects[key] == data
    assert [f["id"] for f in client.get("/api/files").json()["files"]] == [body["id"]]
    [(after,)] = _audit(app_engine, "file.uploaded", body["id"])
    assert after == {"kind": kind, "size_bytes": len(data)}


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("facture.pdf", samples.EXECUTABLE, "file_type_refused"),
        ("image.png", samples.SVG, "file_type_refused"),
        ("page.pdf", samples.HTML, "file_type_refused"),
        ("contrat.docx", samples.DOCM, "file_type_refused"),
        ("contrat.docx", samples.DOCX_WITH_MACRO, "file_type_refused"),
        ("archive.xlsx", samples.PLAIN_ZIP, "file_type_refused"),
        ("photo.png", samples.PDF, "file_type_mismatch"),
        ("releve.pdf", samples.PNG, "file_type_mismatch"),
        ("contrat.xlsx", samples.DOCX, "file_type_mismatch"),
        ("programme.exe", samples.EXECUTABLE, "file_type_refused"),
        ("image.svg", samples.SVG, "file_type_refused"),
        ("vide.pdf", b"", "file_empty"),
    ],
    ids=[
        "executable-deguise",
        "svg-deguise",
        "html-deguise",
        "docm",
        "docx-a-macro",
        "zip",
        "pdf-nomme-png",
        "png-nomme-pdf",
        "docx-nomme-xlsx",
        "exe",
        "svg",
        "vide",
    ],
)
def test_trapped_files_are_refused(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Any,
    store: MemoryFileStore,
    clean_files: None,
    name: str,
    data: bytes,
    code: str,
) -> None:
    csrf = _signed_in(client, idp, create_user(), claims=PASSKEY)

    response = _upload(client, csrf, name, data)

    assert response.status_code in (415, 422) and _code(response) == code
    assert store.objects == {}
    assert client.get("/api/files").json()["files"] == []


def test_too_large_file_is_refused_without_storing_it(
    application: Any,
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Any,
    store: MemoryFileStore,
    clean_files: None,
) -> None:
    application.state.settings = application.state.settings.model_copy(update={"file_max_mb": 1})
    csrf = _signed_in(client, idp, create_user(), claims=PASSKEY)
    big = samples.PDF + b"0" * (1024 * 1024)

    response = _upload(client, csrf, "gros.pdf", big)

    assert response.status_code == 413 and _code(response) == "file_too_large"
    assert store.objects == {}
    # Juste sous la limite : accepté.
    assert _upload(client, csrf, "juste.pdf", big[: 1024 * 1024]).status_code == 201


def test_upload_requires_csrf_and_a_name(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Any,
    store: MemoryFileStore,
    clean_files: None,
) -> None:
    csrf = _signed_in(client, idp, create_user(), claims=PASSKEY)
    no_csrf = client.post("/api/files", content=samples.PDF, headers={"X-File-Name": "a.pdf"})
    assert no_csrf.status_code == 403
    no_name = client.post("/api/files", content=samples.PDF, headers={"X-CSRF-Token": csrf})
    assert no_name.status_code == 422 and _code(no_name) == "file_name_missing"
    assert store.objects == {}


def test_path_in_the_name_is_dropped(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Any,
    store: MemoryFileStore,
    clean_files: None,
) -> None:
    csrf = _signed_in(client, idp, create_user(), claims=PASSKEY)
    response = _upload(client, csrf, "../../etc/passwd.pdf", samples.PDF)
    assert response.status_code == 201 and response.json()["name"] == "passwd.pdf"


def test_download_through_a_single_use_temporary_link(
    client: TestClient,
    idp: FakeOidcProvider,
    clock: Clock,
    create_user: Any,
    store: MemoryFileStore,
    clean_files: None,
    app_engine: Engine,
) -> None:
    csrf = _signed_in(client, idp, create_user(), claims=PASSKEY)
    file_id = _upload(client, csrf, "Reçu mars.pdf", samples.PDF).json()["id"]

    link = _link(client, csrf, file_id)
    assert link.status_code == 200
    url = link.json()["url"]
    assert url.startswith("/api/files/download/") and file_id not in url

    first = client.get(url)
    assert first.status_code == 200 and first.content == samples.PDF
    assert first.headers["content-type"] == "application/pdf"
    assert first.headers["content-disposition"] == "inline; filename*=UTF-8''Re%C3%A7u%20mars.pdf"
    assert first.headers["x-content-type-options"] == "nosniff"
    assert first.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in first.headers["content-security-policy"]
    # Usage unique.
    assert client.get(url).status_code == 404
    [(after,)] = _audit(app_engine, "file.downloaded", file_id)
    assert after == {"confidentiality": "confidential"}

    # Expiré : même réponse qu'inconnu.
    expired = _link(client, csrf, file_id).json()["url"]
    clock.advance(seconds=61)
    csrf = client.get("/api/auth/session").json()["csrf_token"]
    assert client.get(expired).status_code == 404
    assert len(_audit(app_engine, "file.downloaded", file_id)) == 1


def test_office_files_are_always_downloaded(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Any,
    store: MemoryFileStore,
    clean_files: None,
) -> None:
    csrf = _signed_in(client, idp, create_user(), claims=PASSKEY)
    file_id = _upload(client, csrf, "contrat.docx", samples.DOCX).json()["id"]
    response = client.get(_link(client, csrf, file_id).json()["url"])
    assert response.headers["content-disposition"].startswith("attachment;")


def test_someone_else_cannot_reach_my_file(
    application: Any,
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Any,
    store: MemoryFileStore,
    clean_files: None,
) -> None:
    """Périmètre (IDOR) : ni liste, ni lien, ni jeton volé ; 404 sans révéler l'existence."""
    owner_csrf = _signed_in(client, idp, create_user(), claims=PASSKEY)
    file_id = _upload(client, owner_csrf, "releve.pdf", samples.PDF).json()["id"]
    stolen = _link(client, owner_csrf, file_id).json()["url"]

    other = TestClient(application, base_url="https://jini.test", follow_redirects=False)
    other_csrf = _signed_in(other, idp, create_user(), claims=PASSKEY)
    assert other.get("/api/files").json()["files"] == []
    refused = _link(other, other_csrf, file_id)
    assert refused.status_code == 404 and _code(refused) == "file_not_found"
    assert _link(other, other_csrf, "00000000-0000-0000-0000-000000000001").status_code == 404
    assert other.get(stolen).status_code == 404
    # Le jeton volé n'a pas été consommé par la tentative : son titulaire s'en sert encore.
    assert client.get(stolen).status_code == 200


def test_altered_content_in_storage_is_not_served(
    client: TestClient,
    idp: FakeOidcProvider,
    create_user: Any,
    store: MemoryFileStore,
    clean_files: None,
) -> None:
    csrf = _signed_in(client, idp, create_user(), claims=PASSKEY)
    file_id = _upload(client, csrf, "releve.pdf", samples.PDF).json()["id"]
    [key] = store.objects
    store.objects[key] = b"%PDF-1.7 falsifie"

    response = client.get(_link(client, csrf, file_id).json()["url"])

    assert response.status_code == 409 and _code(response) == "file_integrity_error"


def test_files_are_append_only(app_engine: Engine, migrated_db: None) -> None:
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.files SET original_name = 'x'",
            "DELETE FROM jini.files",
        ):
            with pytest.raises(DBAPIError, match="permission"):
                c.execute(text(statement))
            c.rollback()
