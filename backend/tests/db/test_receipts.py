"""Justificatifs d'une dépense ou d'un bien (§4.7, RG-19) : visibles par qui voit la fiche, par un
lien à usage unique ; invisibles pour les autres, même avec un lien déjà créé. Noms inventés."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from jini.files.storage import MemoryFileStore

from .test_assets import _laptop
from .test_expenses import Office, _upload
from .test_expenses import office as office

PDF = b"%PDF"


@pytest.fixture(autouse=True)
def store(application: Any) -> MemoryFileStore:
    memory = MemoryFileStore()
    application.state.file_store = memory
    return memory


def _call(place: Office, sub: str, method: str, path: str, body: Any = None) -> Any:
    client, csrf = place.team.as_(sub)
    return client.request(method, path, json=body, headers=csrf)


def _expense(place: Office) -> tuple[str, str]:
    employee = place.team.employee
    expense = place.submit(employee).json()["id"]
    file_id = _upload(place, employee)
    added = _call(
        place, employee, "POST", f"/api/expenses/{expense}/files", {"file_ids": [file_id]}
    )
    assert added.status_code == 200, added.text
    return expense, file_id


def _asset(place: Office) -> tuple[str, str]:
    finance = place.team.finance
    created = _call(place, finance, "POST", "/api/assets", _laptop(place))
    assert created.status_code == 201, created.text
    asset, file_id = created.json()["id"], _upload(place, finance)
    path = f"/api/assets/{asset}/files"
    added = _call(place, finance, "POST", path, {"file_ids": [file_id]})
    assert added.status_code == 200 and added.json()["files"] == 1, added.text
    return asset, file_id


@pytest.mark.parametrize("module", ["expenses", "assets"])
def test_receipt_routes_need_a_session(client: TestClient, module: str) -> None:
    nobody = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/api/{module}/{nobody}/files").status_code == 401
    assert client.get(f"/api/{module}/files/download/x").status_code == 401
    link = client.post(f"/api/{module}/{nobody}/files/{nobody}/link")
    assert link.status_code in (401, 403)


@pytest.mark.parametrize("module", ["expenses", "assets"])
def test_whoever_sees_the_record_opens_its_receipt_once(office: Office, module: str) -> None:
    record, file_id = _expense(office) if module == "expenses" else _asset(office)
    president = office.team.president
    listed = _call(office, president, "GET", f"/api/{module}/{record}/files")
    assert [f["id"] for f in listed.json()["files"]] == [file_id]
    path = f"/api/{module}/{record}/files/{file_id}/link"
    url = _call(office, president, "POST", path).json()["url"]
    assert url.startswith(f"/api/{module}/files/download/")
    served = _call(office, president, "GET", url)
    assert served.status_code == 200 and served.content.startswith(PDF)
    assert _call(office, president, "GET", url).status_code == 404  # une seule fois
    # Le fichier lui-même reste celui de son auteur : aucun accès par la route personnelle.
    own = _call(office, president, "POST", f"/api/files/{file_id}/link")
    assert own.status_code == 404


def test_a_colleague_without_the_record_gets_nothing(office: Office) -> None:
    asset, file_id = _asset(office)
    employee = office.team.employee
    assert _call(office, employee, "GET", f"/api/assets/{asset}/files").status_code == 404
    link = f"/api/assets/{asset}/files/{file_id}/link"
    assert _call(office, employee, "POST", link).status_code == 404
    # Ni ajouter une pièce à un bien qu'il ne gère pas.
    mine = {"file_ids": [_upload(office, employee)]}
    path = f"/api/assets/{asset}/files"
    assert _call(office, employee, "POST", path, mine).status_code == 404


def test_a_link_works_for_its_owner_and_module_only(office: Office) -> None:
    expense, file_id = _expense(office)
    team = office.team
    path = f"/api/expenses/{expense}/files/{file_id}/link"
    url = _call(office, team.president, "POST", path).json()["url"]
    assert _call(office, team.finance, "GET", url).status_code == 404  # lien d'une autre personne
    token = url.rsplit("/", 1)[1]
    # Même jeton, autre module : le fichier n'est joint à aucun bien.
    assert (
        _call(office, team.president, "GET", f"/api/assets/files/download/{token}").status_code
        == 404
    )
    assert _call(office, team.president, "GET", url).status_code == 200


def test_a_file_that_is_not_attached_has_no_link(office: Office) -> None:
    expense, _ = _expense(office)
    other = _upload(office, office.team.employee)
    path = f"/api/expenses/{expense}/files/{other}/link"
    assert _call(office, office.team.president, "POST", path).status_code == 404


def test_one_attaches_only_their_own_files(office: Office) -> None:
    asset, _ = _asset(office)
    foreign = _upload(office, office.team.employee)
    path = f"/api/assets/{asset}/files"
    refused = _call(office, office.team.finance, "POST", path, {"file_ids": [foreign]})
    assert refused.status_code == 422
