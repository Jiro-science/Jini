"""Objectifs (§6.G) : création par la direction, confidentialité, droits du porteur et des pôles
concernés, statut, abandon motivé, avancement, historique. Noms inventés."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .capital_support import _code
from .test_expenses import Office
from .test_expenses import office as office


def _post(place: Office, sub: str, path: str, body: Any = None) -> Any:
    client, csrf = place.team.as_(sub)
    return client.post(path, json=body, headers=csrf)


def _list(place: Office, sub: str) -> list[dict[str, Any]]:
    client, _ = place.team.as_(sub)
    return list(client.get("/api/objectives").json()["objectives"])


def test_objectives_need_a_session(client: TestClient) -> None:
    assert client.get("/api/objectives").status_code == 401


def test_the_lifecycle_of_an_objective(office: Office, migrator_engine: Engine) -> None:
    team = office.team
    body = {
        "title": "Lancer le paiement mobile",
        "rationale": "Toucher les chauffeurs sans compte bancaire",
        "priority": "high",
        "department_ids": [office.ops],
        "items": ["Choisir l'agrégateur", "Tester avec dix chauffeurs"],
    }
    # L'employé ne crée pas ; la direction (ici le responsable de pôle) crée.
    assert _post(office, team.employee, "/api/objectives", body).status_code == 403
    created = _post(office, office.head, "/api/objectives", body)
    assert created.status_code == 201, created.text
    objective = created.json()
    assert objective["status"] == "to_do" and objective["priority"] == "high"
    assert objective["progress"] == "0"
    # Porteur, 18/11/2026 : l'objectif global est visible de tous, pas ses détails ; le porteur
    # et la direction modifient (pas d'objectifs par pôle pour l'instant).
    seen = _list(office, team.employee)[0]
    assert seen["can_edit"] is False and seen["details"] is False
    assert seen["title"] == "Lancer le paiement mobile" and seen["progress"] == "0"
    assert seen["rationale"] is None and seen["items"] == [] and seen["history"] == []
    assert seen["departments"] == []
    path = f"/api/objectives/{objective['id']}"
    assert (
        _post(office, team.employee, f"{path}/status", {"status": "in_progress"}).status_code == 403
    )
    assert (
        _post(office, office.head, f"{path}/status", {"status": "in_progress"}).status_code == 200
    )
    item = objective["items"][0]["id"]
    done = _post(
        office, office.head, f"/api/objectives/items/{item}/status", {"status": "achieved"}
    )
    assert done.json()["progress"] == "50"
    assert _list(office, team.employee)[0]["progress"] == "50"  # l'avancement reste visible
    refused = _post(office, office.head, f"{path}/status", {"status": "abandoned"})
    assert _code(refused) == "objective_status_refused"  # pourquoi obligatoire
    abandoned = _post(
        office,
        office.head,
        f"{path}/status",
        {"status": "abandoned", "reason": "Partenaire perdu"},
    )
    assert abandoned.json()["status"] == "abandoned"
    assert len(abandoned.json()["history"]) >= 4
    again = _post(office, office.head, f"{path}/status", {"status": "in_progress"})
    assert _code(again) == "objective_status_refused"  # figé
    with migrator_engine.begin() as c:
        for table in ("objective_events", "objective_items", "objective_departments", "objectives"):
            c.execute(text(f"DELETE FROM jini.{table}"))  # noqa: S608 (nom fixe)


def test_confidentiality(office: Office, migrator_engine: Engine) -> None:
    team = office.team
    body = {
        "title": "Levée de fonds 2027",
        "rationale": "Financer l'expansion",
        "confidentiality": "founders",
    }
    created = _post(office, team.president, "/api/objectives", body)
    assert created.status_code == 201, created.text
    assert _list(office, team.founder) and _list(office, team.president)  # porteur
    assert _list(office, team.employee) == [] and _list(office, team.finance) == []
    client, csrf = team.as_(team.employee)
    hidden = client.post(
        f"/api/objectives/{created.json()['id']}/status", json={"status": "blocked"}, headers=csrf
    )
    assert hidden.status_code == 404
    with migrator_engine.begin() as c:
        for table in ("objective_events", "objective_items", "objective_departments", "objectives"):
            c.execute(text(f"DELETE FROM jini.{table}"))  # noqa: S608 (nom fixe)
