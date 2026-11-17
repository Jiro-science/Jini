"""Import de l'Excel du registre par l'API (#88) : prévisualisation, proposition, périmètre."""

from typing import Any
from urllib.parse import quote

import pytest
from sqlalchemy import Engine, text
from test_capital_importer import HEADER, xlsx

from jini.files.storage import MemoryFileStore

from .capital_support import Team, _code, _register, _view


@pytest.fixture
def store(application: Any) -> MemoryFileStore:
    memory = MemoryFileStore()
    application.state.file_store = memory
    return memory


def _profile(migrator_engine: Engine, sub: str, given: str, family: str) -> None:
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name) "
                "SELECT id, :g, :f FROM jini.users WHERE idp_subject = :s"
            ),
            {"g": given, "f": family, "s": sub},
        )


def _upload(team: Team, sub: str, data: bytes, name: str = "registre.xlsx") -> str:
    client, csrf = team.as_(sub)
    response = client.post(
        "/api/files",
        content=data,
        headers={**csrf, "X-File-Name": quote(name), "Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _post(team: Team, sub: str, path: str, body: Any) -> Any:
    client, csrf = team.as_(sub)
    return client.post(path, json=body, headers=csrf)


@pytest.fixture
def register(team: Team, app_engine: Engine, migrator_engine: Engine) -> bytes:
    _profile(migrator_engine, team.associate, "Ali", "Associé")
    _register(team, app_engine, team.associate, "external_shareholder")
    yield xlsx(
        [
            HEADER,
            [
                "Ali Associé",
                "Souscription",
                "2024-03-01",
                100,
                10000,
                1000000,
                "XAF",
                "2026-12-31",
                None,
            ],
            ["Ali Associé", "Libération", "2024-04-01", None, None, 400000, "XAF", None, None],
            ["Inconnu", "Souscription", "2024-03-01", 10, 1, 10, "XAF", None, None],
        ]
    )
    with migrator_engine.begin() as c:
        c.execute(text("DELETE FROM jini.person_profiles WHERE family_name = 'Associé'"))


def test_preview_then_import_proposes_the_good_lines(
    team: Team, store: MemoryFileStore, register: bytes
) -> None:
    file_id = _upload(team, team.finance, register)
    preview = _post(team, team.finance, "/api/capital/import/preview", {"file_id": file_id})
    assert preview.status_code == 200
    rows = preview.json()["rows"]
    assert [r["problems"] for r in rows] == [[], [], ["Actionnaire inconnu"]]

    refused = _post(
        team, team.finance, "/api/capital/import", {"file_id": file_id, "lines": [2, 3, 4]}
    )
    assert refused.status_code == 422 and _code(refused) == "import_line_problem"
    done = _post(team, team.finance, "/api/capital/import", {"file_id": file_id, "lines": [2, 3]})
    assert done.status_code == 201 and done.json() == {"created": 2, "blocked": 0}
    movements = _view(team, team.president).json()["movements"]
    assert {m["type"] for m in movements} == {"subscription", "capital_payment"}
    assert all(m["status"] == "proposed" for m in movements)  # circuit 5.2 : rien d'effectif


def test_import_is_reserved_and_scoped(team: Team, store: MemoryFileStore, register: bytes) -> None:
    file_id = _upload(team, team.finance, register)
    # Le Président ne propose pas (la finance existe) ; un fichier d'autrui reste invisible.
    assert (
        _post(team, team.founder, "/api/capital/import/preview", {"file_id": file_id}).status_code
        == 403
    )
    other = _post(team, team.president, "/api/capital/import/preview", {"file_id": file_id})
    assert other.status_code == 404
    pdf = _upload(team, team.finance, b"%PDF-1.7\n%%EOF\n", "registre.pdf")
    wrong = _post(team, team.finance, "/api/capital/import/preview", {"file_id": pdf})
    assert wrong.status_code == 415 and _code(wrong) == "import_type_refused"
    unknown_line = _post(
        team, team.finance, "/api/capital/import", {"file_id": file_id, "lines": [99]}
    )
    assert _code(unknown_line) == "import_line_unknown"


def test_workbook_preview_reads_sheets_without_writing(
    team: Team, store: MemoryFileStore, migrator_engine: Engine
) -> None:
    from test_workbook_preview import _full_workbook

    file_id = _upload(team, team.finance, _full_workbook(), "compta.xlsx")
    path = "/api/capital/import/workbook/preview"
    response = _post(team, team.finance, path, {"file_id": file_id})
    assert response.status_code == 200, response.text
    tables = response.json()["tables"]
    assert [t["status"] for t in tables] == [
        "awaiting_share_value",
        "awaiting_nature",
        "promises_awaiting_prices",
        "promises_awaiting_prices",
        "loans_module_pending",
    ]
    # Montants en texte décimal exact.
    assert tables[0]["lines"][0]["amounts"]["montant a apporter"] == "438000"
    with migrator_engine.begin() as c:
        assert c.execute(text("SELECT count(*) FROM jini.capital_movements")).scalar() == 0


def test_workbook_preview_is_reserved_and_scoped(
    team: Team, store: MemoryFileStore, register: bytes
) -> None:
    path = "/api/capital/import/workbook/preview"
    file_id = _upload(team, team.finance, register)
    assert _post(team, team.founder, path, {"file_id": file_id}).status_code == 403
    assert _post(team, team.president, path, {"file_id": file_id}).status_code == 404
    pdf = _upload(team, team.finance, b"%PDF-1.7\n%%EOF\n", "registre.pdf")
    wrong = _post(team, team.finance, path, {"file_id": pdf})
    assert wrong.status_code == 415 and _code(wrong) == "import_type_refused"


def test_workbook_preview_refuses_unauthenticated_access(client: Any) -> None:
    response = client.post("/api/capital/import/workbook/preview", json={})
    assert response.status_code == 401
