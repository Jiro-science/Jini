"""Import du classeur réel avec paramètres (porteur, 17/11/2026) : aperçu, enregistrement tout ou
rien, propositions du circuit 5.2, choix gardés, second import refusé. Noms inventés."""

import io
from collections.abc import Iterator
from typing import Any
from urllib.parse import quote

import pytest
from openpyxl import Workbook
from sqlalchemy import Engine, text

from jini.files.storage import MemoryFileStore

from .capital_support import Team, _code, _register

PREVIEW = "/api/capital/import/workbook/preview"
COMMIT = "/api/capital/import/workbook"


def _book() -> bytes:
    """Classeur cohérent : apports (Feuil1), charges fixes (Feuil2), promesses (Feuil3), prêts."""
    book = Workbook()
    capital = book.active
    assert capital is not None
    capital.title = "Feuil1"
    for row in (
        ["COFONDATEUR", "MONTANT A APPORTER", "MONTANT APPORTE", "DETTE"],
        ["Awa Exemple", "438,000 FCFA", "632,000 FCFA", "-"],
        ["Bilal Fictif", "292,000 FCFA", "0 FCFA", "292,000"],
    ):
        capital.append(row)
    charges = book.create_sheet("Feuil2")
    charges.append([None, "NOVEMBRE", None, None])
    charges.append(["CONFONDATEURS", "MA", "MS", "DETTE"])
    charges.append(["Awa Exemple", 144150, 144150, 0])
    promises = book.create_sheet("Feuil3")
    promises.append(["INVESTISSEURS", "APPLICATION PHASE 1", "SOMME TOTALE"])
    promises.append(["Carla Inventée", "500,000 FCFA", "500,000 FCFA"])
    loans = book.create_sheet("Feuil4")
    loans.append(["BAILLEURS", "DETTE", "INTERET MENSUEL", "STATUT"])
    loans.append(["Eve Supposée", "1,000,000 FCFA", "5 %", "En cours"])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


SETTINGS: dict[str, Any] = {
    "share_value": "2000",
    "phase_prices": {"application phase 1": "1000"},
    "charges_nature": "donation",
    "charges_rationale": "Versements des cofondateurs pour le loyer : don",
    "occurred_on": "2025-11-01",
    "excess": [
        {
            "sheet": "Feuil1",
            "line": 2,
            "choice": "additional_subscription",
            "rationale": "Souscription complémentaire décidée en assemblée",
        }
    ],
}


@pytest.fixture
def store(application: Any) -> MemoryFileStore:
    memory = MemoryFileStore()
    application.state.file_store = memory
    return memory


@pytest.fixture
def people(team: Team, app_engine: Engine, migrator_engine: Engine) -> Iterator[None]:
    with migrator_engine.begin() as c:
        for sub, given, family in (
            (team.associate, "Awa", "Exemple"),
            (team.founder, "Bilal", "Fictif"),
        ):
            c.execute(
                text(
                    "INSERT INTO jini.person_profiles (user_id, given_name, family_name) "
                    "SELECT id, :g, :f FROM jini.users WHERE idp_subject = :s"
                ),
                {"g": given, "f": family, "s": sub},
            )
    _register(team, app_engine, team.associate, "external_shareholder")
    _register(team, app_engine, team.founder, "founder")
    yield
    with migrator_engine.begin() as c:
        c.execute(
            text("DELETE FROM jini.person_profiles WHERE family_name IN ('Exemple', 'Fictif')")
        )


def _upload(team: Team, sub: str, data: bytes) -> str:
    client, csrf = team.as_(sub)
    response = client.post(
        "/api/files",
        content=data,
        headers={
            **csrf,
            "X-File-Name": quote("compta.xlsx"),
            "Content-Type": "application/octet-stream",
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _post(team: Team, sub: str, path: str, body: Any) -> Any:
    client, csrf = team.as_(sub)
    return client.post(path, json=body, headers=csrf)


def _count(engine: Engine, table: str) -> int:
    with engine.begin() as c:
        query = text(f"SELECT count(*) FROM jini.{table}")  # noqa: S608 (nom fixe)
        return int(c.execute(query).scalar_one())


def test_preview_computes_with_the_parameters_and_writes_nothing(
    team: Team, store: MemoryFileStore, people: None, migrator_engine: Engine
) -> None:
    file_id = _upload(team, team.finance, _book())
    bare = _post(team, team.finance, PREVIEW, {"file_id": file_id})
    assert bare.status_code == 200, bare.text
    assert bare.json()["phases"] == ["application phase 1"]
    assert not any(line["ready"] for line in bare.json()["plan"] if line["sheet"] == "Feuil1")
    full = _post(team, team.finance, PREVIEW, {"file_id": file_id, "settings": SETTINGS}).json()
    awa = next(p for p in full["plan"] if (p["sheet"], p["line"]) == ("Feuil1", 2))
    assert awa["ready"] and [s["shares"] for s in awa["subscribe"]] == [219, 97]
    carla = next(p for p in full["plan"] if p["sheet"] == "Feuil3")
    assert carla["promised"] == {"application phase 1": 500} and carla["subscribe"] == []
    assert full["already_imported"] is False
    assert _count(migrator_engine, "capital_movements") == 0
    assert _count(migrator_engine, "capital_imports") == 0


def test_commit_proposes_movements_and_keeps_every_choice(
    team: Team, store: MemoryFileStore, people: None, migrator_engine: Engine
) -> None:
    file_id = _upload(team, team.finance, _book())
    body = {"file_id": file_id, "settings": SETTINGS, "rationale": "Reprise du classeur COMPTA"}
    response = _post(team, team.finance, COMMIT, body)
    assert response.status_code == 201, response.text
    # Awa : souscription + libération, complément + libération ; Bilal : souscription seule.
    assert response.json()["movements"] == 5 and response.json()["kept"] == 5
    with migrator_engine.begin() as c:
        types = {r[0] for r in c.execute(text("SELECT type FROM jini.capital_movements"))}
        lines = {
            (r[0], r[1]): tuple(r[2:])
            for r in c.execute(
                text(
                    "SELECT sheet, row, shareholder_id IS NOT NULL, label, choice, promised "
                    "FROM jini.capital_import_lines"
                )
            )
        }
    assert types == {"subscription", "capital_payment"}
    assert lines[("Feuil1", 2)][:3] == (True, None, "additional_subscription")
    assert lines[("Feuil2", 3)][2] == "donation"
    # Une personne inconnue de Jini : son libellé seul ; promesse gardée hors du registre.
    assert lines[("Feuil3", 2)][:2] == (False, "Carla Inventée")
    assert lines[("Feuil3", 2)][3] == {"application phase 1": 500}
    assert lines[("Feuil4", 2)][1] == "Eve Supposée"
    # Le même classeur ne s'importe pas deux fois, même téléversé de nouveau.
    again = _upload(team, team.finance, _book())
    second = _post(team, team.finance, COMMIT, {**body, "file_id": again})
    assert second.status_code == 409 and _code(second) == "import_already_done"
    preview = _post(team, team.finance, PREVIEW, {"file_id": again, "settings": SETTINGS})
    assert preview.json()["already_imported"] is True


def test_a_blocked_line_refuses_everything(
    team: Team, store: MemoryFileStore, people: None, migrator_engine: Engine
) -> None:
    file_id = _upload(team, team.finance, _book())
    odd = {**SETTINGS, "share_value": "10000"}  # 438 000 ÷ 10 000 = 43,8
    body = {"file_id": file_id, "settings": odd, "rationale": "Essai"}
    response = _post(team, team.finance, COMMIT, body)
    assert response.status_code == 422 and _code(response) == "import_line_problem"
    body = {"file_id": file_id, "settings": {**SETTINGS, "excess": []}, "rationale": "Essai"}
    response = _post(team, team.finance, COMMIT, body)
    assert response.status_code == 422 and "excédent" in response.json()["detail"]["message"]
    assert _count(migrator_engine, "capital_movements") == 0
    assert _count(migrator_engine, "capital_imports") == 0


def test_rationales_are_required(team: Team, store: MemoryFileStore, people: None) -> None:
    file_id = _upload(team, team.finance, _book())
    body = {"file_id": file_id, "settings": SETTINGS, "rationale": "x"}
    assert _post(team, team.finance, COMMIT, body).status_code == 422
    no_why = {**SETTINGS, "charges_rationale": None}
    body = {"file_id": file_id, "settings": no_why}
    assert _post(team, team.finance, PREVIEW, body).status_code == 422
    bad_excess = {**SETTINGS, "excess": [{**SETTINGS["excess"][0], "rationale": ""}]}
    body = {"file_id": file_id, "settings": bad_excess}
    assert _post(team, team.finance, PREVIEW, body).status_code == 422


def test_import_is_reserved_and_scoped(team: Team, store: MemoryFileStore, people: None) -> None:
    file_id = _upload(team, team.finance, _book())
    body = {"file_id": file_id, "settings": SETTINGS, "rationale": "Reprise du classeur"}
    assert _post(team, team.founder, COMMIT, body).status_code == 403
    assert _post(team, team.president, COMMIT, body).status_code == 404  # fichier d'autrui


def test_import_refuses_unauthenticated_access(client: Any) -> None:
    assert client.post(COMMIT, json={}).status_code == 401
    assert client.post(PREVIEW, json={}).status_code == 401
