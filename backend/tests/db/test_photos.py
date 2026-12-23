"""Photo de l'organigramme : chacun la sienne, facultative, sans métadonnées. Noms inventés."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.files.storage import MemoryFileStore

from .test_expenses import Office
from .test_expenses import office as office

JPEG = b"\xff\xd8\xff\xe0\x00\x07JFIF\x00\xff\xda\x00\x02image\xff\xd9"
EXIF = b"\xff\xd8\xff\xe1\x00\x0aExif\x00\x00GP\xff\xda\x00\x02image\xff\xd9"


@pytest.fixture(autouse=True)
def store(application: Any) -> MemoryFileStore:
    memory = MemoryFileStore()
    application.state.file_store = memory
    return memory


def _upload(place: Office, sub: str, data: bytes, name: str = "moi.jpg") -> str:
    client, csrf = place.team.as_(sub)
    sent = client.post("/api/files", content=data, headers={**csrf, "X-File-Name": name})
    assert sent.status_code == 201, sent.text
    return str(sent.json()["id"])


def _set(place: Office, sub: str, file_id: str | None) -> Any:
    client, csrf = place.team.as_(sub)
    return client.put("/api/account/photo", json={"file_id": file_id}, headers=csrf)


def _with_photo(place: Office, sub: str) -> list[str]:
    client, _ = place.team.as_(sub)
    people = client.get("/api/directory").json()["people"]
    return [p["user_id"] for p in people if p["photo"]]


def test_photo_routes_need_a_session(client: TestClient) -> None:
    nobody = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/api/directory/{nobody}/photo").status_code == 401
    assert client.put("/api/account/photo", json={"file_id": None}).status_code in (401, 403)


def test_a_colleague_sees_the_chosen_photo_until_it_is_removed(
    office: Office, migrator_engine: Engine
) -> None:
    employee, president = office.team.employee, office.team.president
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "SELECT id, 'Lina', 'Exemple', 'lina@example.org' FROM jini.users "
                "WHERE idp_subject = :sub ON CONFLICT (user_id) DO NOTHING"
            ),
            {"sub": employee},
        )
    assert _with_photo(office, president) == []
    assert _set(office, employee, _upload(office, employee, JPEG)).status_code == 200
    [person] = _with_photo(office, president)
    client, _ = office.team.as_(president)
    served = client.get(f"/api/directory/{person}/photo")
    assert served.status_code == 200 and served.content == JPEG
    assert served.headers["content-type"] == "image/jpeg"
    assert _set(office, employee, None).json() == {"photo": None}
    client, _ = office.team.as_(president)
    assert client.get(f"/api/directory/{person}/photo").status_code == 404
    assert _with_photo(office, president) == []


def test_nobody_uses_the_file_of_someone_else(office: Office) -> None:
    file_id = _upload(office, office.team.president, JPEG)
    assert _set(office, office.team.employee, file_id).status_code == 404


@pytest.mark.parametrize(
    ("data", "name"),
    [
        (EXIF, "moi.jpg"),
        # Audit G8 : octet de remplissage, IPTC, commentaire, bloc après l'image ou entre deux.
        (JPEG[:2] + b"\xff" + EXIF[2:], "a.jpg"),
        (JPEG[:2] + b"\xff\xed\x00\x0ePhotoshop 3" + JPEG[2:], "a.jpg"),
        (JPEG[:2] + b"\xff\xfe\x00\x06lieu" + JPEG[2:], "a.jpg"),
        (JPEG + EXIF[2:14], "a.jpg"),
        (JPEG[:-2] + EXIF[2:14] + b"\xff\xd9", "a.jpg"),
        (JPEG[:-2], "a.jpg"),
        (b"%PDF-1.7", "moi.pdf"),
        (JPEG + b"0" * 700_000, "a.jpg"),
    ],
)
def test_metadata_other_types_and_heavy_photos_are_refused(
    office: Office, data: bytes, name: str
) -> None:
    employee = office.team.employee
    refused = _set(office, employee, _upload(office, employee, data, name))
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "photo_refused"
