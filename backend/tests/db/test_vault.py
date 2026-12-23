"""Coffre-fort documentaire (§6.F) : ajout par la finance et le Président, confidentialité,
pièce d'identité réservée aux fondateurs, versions, lien temporaire audité, échéances, ajout
seul. Noms inventés."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import file_samples as samples
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from jini.dates import local_day
from jini.mail import MemorySender

from .capital_support import Team, _code
from .test_files import _upload
from .test_files import store as store


def _file(team: Team, sub: str, name: str = "statuts.pdf") -> str:
    client, csrf = team.as_(sub)
    response = _upload(client, csrf["X-CSRF-Token"], name, samples.PDF)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _add(team: Team, sub: str, **body: Any) -> Any:
    client, csrf = team.as_(sub)
    return client.post("/api/vault", json=body, headers=csrf)


def _titles(team: Team, sub: str) -> set[str]:
    client, _ = team.as_(sub)
    return {d["title"] for d in client.get("/api/vault").json()["documents"]}


def test_the_vault_needs_a_session(client: TestClient) -> None:
    assert client.get("/api/vault").status_code == 401
    assert client.post("/api/vault", json={}).status_code in (401, 403)


def test_each_document_reaches_the_appropriate_people(
    team: Team, store: Any, app_engine: Engine
) -> None:
    """« Les personnes appropriées » : rôles, personnes précises ; les fondateurs voient tout."""
    employee = team.user_id(app_engine, team.employee)
    for title, extra in (
        ("Assurance flotte", {"roles": ["all"], "category": "insurance"}),
        ("Contrat de bail", {"roles": ["president", "finance"]}),
        ("Contrat du chauffeur", {"person_ids": [employee]}),
        ("Note interne", {}),
    ):
        added = _add(
            team,
            team.finance,
            title=title,
            file_id=_file(team, team.finance),
            **{"category": "contract", **extra},
        )
        assert added.status_code == 201, added.text
    assert _titles(team, team.employee) == {"Assurance flotte", "Contrat du chauffeur"}
    assert _titles(team, team.president) == {"Assurance flotte", "Contrat de bail"}
    # La finance voit ce qu'elle a ajouté ; un fondateur voit tout.
    assert _titles(team, team.finance) == {
        "Assurance flotte",
        "Contrat de bail",
        "Contrat du chauffeur",
        "Note interne",
    }
    assert _titles(team, team.founder) == _titles(team, team.finance)
    # Le public n'est montré qu'à qui ajoute et aux fondateurs.
    client, _ = team.as_(team.employee)
    assert all(d["audience"] is None for d in client.get("/api/vault").json()["documents"])
    # Un employé n'ajoute rien, même avec son propre fichier ; un rôle inconnu est refusé.
    own = _file(team, team.employee)
    body = {"title": "Facture", "category": "other", "roles": ["all"], "file_id": own}
    assert _code(_add(team, team.employee, **body)) == "vault_add_refused"
    unknown = _add(
        team,
        team.finance,
        title="Facture",
        category="other",
        roles=["ami"],
        file_id=_file(team, team.finance),
    )
    assert _code(unknown) == "vault_add_refused"
    ghost = _add(
        team,
        team.finance,
        title="Facture",
        category="other",
        person_ids=[str(uuid.uuid4())],
        file_id=_file(team, team.finance),
    )
    assert _code(ghost) == "vault_audience_unknown"


def test_personal_documents_stay_personal(
    team: Team, store: Any, app_engine: Engine, migrator_engine: Engine
) -> None:
    """Porteur, 18/11/2026 : « les infos personnelles doivent le rester ». Une pièce d'identité
    n'est vue que par la personne concernée et les personnes choisies, pas d'office par les
    fondateurs, jamais par « tout le monde »."""
    employee = team.user_id(app_engine, team.employee)
    missing = _add(
        team,
        team.finance,
        title="Pièce d'Eli",
        category="official_id",
        file_id=_file(team, team.finance),
    )
    assert _code(missing) == "vault_add_refused"  # personne concernée exigée
    everyone = _add(
        team,
        team.finance,
        title="Pièce d'Eli",
        category="official_id",
        roles=["all"],
        concerns_user_id=employee,
        file_id=_file(team, team.finance),
    )
    assert _code(everyone) == "vault_add_refused"
    ok = _add(
        team,
        team.finance,
        title="Pièce d'Eli",
        category="official_id",
        roles=["president"],
        concerns_user_id=employee,
        file_id=_file(team, team.finance),
    )
    assert ok.status_code == 201, ok.text
    assert "Pièce d'Eli" in _titles(team, team.employee)  # la personne concernée
    assert "Pièce d'Eli" in _titles(team, team.president)  # choisi
    assert "Pièce d'Eli" not in _titles(team, team.founder)  # pas d'office
    assert "Pièce d'Eli" not in _titles(team, team.associate)
    # La base refuse toujours d'ouvrir le niveau d'une pièce d'identité.
    with migrator_engine.connect() as c:
        try:
            c.execute(
                text(
                    "UPDATE jini.vault_documents SET confidentiality = 'all' "
                    "WHERE category = 'official_id'"
                )
            )
        except Exception as error:
            assert "identity_restricted" in str(error)
        else:
            raise AssertionError("contrainte absente")


def test_someone_elses_file_and_versions(team: Team, store: Any) -> None:
    theirs = _file(team, team.president)
    assert (
        _code(
            _add(
                team,
                team.finance,
                title="Vol",
                category="other",
                roles=["finance"],
                file_id=theirs,
            )
        )
        == "file_not_found"
    )
    first = _add(
        team,
        team.finance,
        title="Assurance 2026",
        category="insurance",
        roles=["all"],
        file_id=_file(team, team.finance),
    ).json()
    second = _add(
        team,
        team.finance,
        title="Assurance 2027",
        category="insurance",
        roles=["all"],
        file_id=_file(team, team.finance),
        replaces_id=first["id"],
    )
    assert second.status_code == 201, second.text
    again = _add(
        team,
        team.finance,
        title="Doublon",
        category="insurance",
        roles=["all"],
        file_id=_file(team, team.finance),
        replaces_id=first["id"],
    )
    assert _code(again) == "vault_version_refused"
    client, _ = team.as_(team.employee)
    documents = client.get("/api/vault").json()["documents"]
    assert [d["title"] for d in documents] == ["Assurance 2027"]
    assert [v["id"] for v in documents[0]["previous"]] == [first["id"]]


def test_a_link_is_personal_single_use_and_audited(
    team: Team, store: Any, app_engine: Engine
) -> None:
    document = _add(
        team,
        team.finance,
        title="Contrat de bail",
        category="contract",
        roles=["president", "general_manager", "finance"],
        file_id=_file(team, team.finance),
    ).json()
    url = f"/api/vault/{document['id']}/link"
    employee, employee_csrf = team.as_(team.employee)
    assert employee.post(url, headers=employee_csrf).status_code == 404  # invisible
    founder, founder_csrf = team.as_(team.founder)
    link = founder.post(url, headers=founder_csrf).json()["url"]
    assert employee.get(link).status_code == 404  # lien d'une autre personne
    served = founder.get(link)
    assert served.status_code == 200 and served.content == samples.PDF
    assert founder.get(link).status_code == 404  # usage unique
    # Le lien de la route des fichiers personnels ne sert pas un document du coffre.
    token = link.rsplit("/", 1)[1]
    assert founder.get(f"/api/files/download/{token}").status_code == 404
    with app_engine.connect() as c:
        actions = (
            c.execute(
                text(
                    "SELECT action FROM jini.audit_events "
                    "WHERE resource_id = :d ORDER BY occurred_at"
                ),
                {"d": document["id"]},
            )
            .scalars()
            .all()
        )
    assert actions == ["vault.document_added", "vault.consulted", "file.downloaded"]


def test_expiries_are_announced_once(
    team: Team, store: Any, application: Any, app_engine: Engine, migrator_engine: Engine
) -> None:
    from jini.vault.service import alert_expiries

    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "SELECT id, 'Fia', 'Fictive', 'finance@example.org' FROM jini.users "
                "WHERE idp_subject = :s"
            ),
            {"s": team.finance},
        )
    soon = local_day(datetime.now(UTC)) + timedelta(days=10)
    added = _add(
        team,
        team.finance,
        title="Assurance flotte",
        category="insurance",
        roles=["all"],
        file_id=_file(team, team.finance),
        expires_on=soon.isoformat(),
    )
    assert added.json()["expiry"] == "expiring"
    sender = MemorySender(application.state.settings)
    now = datetime.now(UTC)
    assert alert_expiries(app_engine, sender, now, 30) == 1
    assert alert_expiries(app_engine, sender, now, 30) == 0  # une seule fois
    assert alert_expiries(app_engine, sender, now + timedelta(days=11), 30) == 1  # échu
    assert all("Assurance" not in m.text for m in sender.sent)  # aucune donnée dans le mail


def test_sensitive_company_documents_are_never_open_to_all(team: Team, store: Any) -> None:
    """Porteur, 18/11/2026 : « les documents sensibles à l'entreprise ne doivent pas être
    accessibles à tout le monde »."""
    for roles in (["all"], ["employee"]):
        refused = _add(
            team,
            team.finance,
            title="Pacte",
            category="shareholders_agreement",
            roles=roles,
            file_id=_file(team, team.finance),
        )
        assert _code(refused) == "vault_add_refused"
    # Un document courant peut s'ouvrir à tous ; marqué sensible, plus jamais.
    opened = _add(
        team,
        team.finance,
        title="RCCM",
        category="rccm",
        roles=["all"],
        file_id=_file(team, team.finance),
    )
    assert opened.status_code == 201 and opened.json()["sensitive"] is False
    closed = _add(
        team,
        team.finance,
        title="RCCM confidentiel",
        category="rccm",
        roles=["all"],
        sensitive=True,
        file_id=_file(team, team.finance),
    )
    assert _code(closed) == "vault_add_refused"
    assert "RCCM" in _titles(team, team.employee)


def test_the_vault_is_append_only(team: Team, store: Any, app_engine: Engine) -> None:
    _add(
        team,
        team.finance,
        title="Statuts",
        category="statutes",
        roles=["president"],
        file_id=_file(team, team.finance),
    )
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.vault_documents SET title = 'x'",
            "DELETE FROM jini.vault_documents",
        ):
            try:
                c.execute(text(statement))
            except Exception as error:
                assert "permission denied" in str(error)
                c.rollback()
            else:
                raise AssertionError(statement)


def test_a_reading_is_asked_to_people_who_see_the_document(
    team: Team, store: Any, application: Any, app_engine: Engine, migrator_engine: Engine
) -> None:
    """#169 : le Président demande de lire une procédure ; la tâche ne donne aucun droit ;
    « J'ai lu » après avoir ouvert le document ; le demandeur voit qui a lu ; relances."""
    from jini.vault.readings import follow_up_readings

    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "SELECT id, 'Emi', 'Fictive', 'employe@example.org' FROM jini.users "
                "WHERE idp_subject = :s"
            ),
            {"s": team.employee},
        )
    employee = team.user_id(app_engine, team.employee)
    associate = team.user_id(app_engine, team.associate)
    procedure = _add(
        team,
        team.finance,
        title="Procédure de caisse",
        category="other",
        sensitive=False,
        roles=["president", "finance", "employee"],
        file_id=_file(team, team.finance),
    ).json()
    readings = f"/api/vault/{procedure['id']}/readings"
    due = (local_day(datetime.now(UTC)) + timedelta(days=5)).isoformat()
    body = {"kind": "procedure", "person_ids": [employee], "due_on": due, "message": "Avant lundi"}

    president, president_csrf = team.as_(team.president)
    candidates = president.get(f"/api/vault/{procedure['id']}/readers").json()["people"]
    assert employee in {p["id"] for p in candidates}
    assert associate not in {p["id"] for p in candidates}  # ne voit pas le document
    # Refus : sans session, à qui ne voit pas le document, par un employé, échéance passée.
    anonymous = TestClient(application, base_url="https://jini.test")
    assert anonymous.post(readings, json=body).status_code in (401, 403)
    blind = {**body, "person_ids": [associate]}
    assert _code(president.post(readings, json=blind, headers=president_csrf)) == "reading_refused"
    employee_client, employee_csrf = team.as_(team.employee)
    asked_by_employee = employee_client.post(
        readings,
        json={**body, "person_ids": [team.user_id(app_engine, team.president)]},
        headers=employee_csrf,
    )
    assert _code(asked_by_employee) == "reading_refused"
    past = {**body, "due_on": (local_day(datetime.now(UTC)) - timedelta(days=1)).isoformat()}
    assert _code(president.post(readings, json=past, headers=president_csrf)) == (
        "reading_due_invalid"
    )
    # Un document invisible reste introuvable, même pour demander.
    associate_client, _ = team.as_(team.associate)
    assert associate_client.get(f"/api/vault/{procedure['id']}/readers").status_code == 404

    asked = president.post(readings, json=body, headers=president_csrf)
    assert asked.status_code == 201, asked.text
    request_id = asked.json()["id"]
    todo = employee_client.get("/api/todo").json()["tasks"]
    assert any(t["kind"] == "vault_reading" for t in todo)
    mine = next(
        d
        for d in employee_client.get("/api/vault").json()["documents"]
        if d["id"] == procedure["id"]
    )
    assert mine["my_reading"]["id"] == request_id and mine["readings"] == []

    # « J'ai lu » : seulement la personne visée, et après avoir ouvert le document.
    read = f"/api/vault/readings/{request_id}/read"
    assert president.post(read, headers=president_csrf).status_code == 404
    assert _code(employee_client.post(read, headers=employee_csrf)) == "reading_not_opened"
    employee_client.post(f"/api/vault/{procedure['id']}/link", headers=employee_csrf)
    confirmed = employee_client.post(read, headers=employee_csrf)
    assert confirmed.status_code == 200
    assert employee_client.post(read, headers=employee_csrf).json() == confirmed.json()
    assert not any(
        t["kind"] == "vault_reading" for t in employee_client.get("/api/todo").json()["tasks"]
    )
    seen = next(
        d for d in president.get("/api/vault").json()["documents"] if d["id"] == procedure["id"]
    )
    assert [p["read_at"] is not None for p in seen["readings"][0]["people"]] == [True]

    # Relances : une seule fois, jamais une fois lu ; le demandeur prévenu après l'échéance.
    second = president.post(readings, json=body, headers=president_csrf).json()["id"]
    sender = MemorySender(application.state.settings)
    soon = datetime.now(UTC) + timedelta(days=4)
    assert follow_up_readings(app_engine, sender, soon) == 1  # rappel pour la seconde demande
    assert follow_up_readings(app_engine, sender, soon) == 0
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "SELECT id, 'Pia', 'Fictive', 'president@example.org' FROM jini.users "
                "WHERE idp_subject = :s"
            ),
            {"s": team.president},
        )
    assert follow_up_readings(app_engine, sender, soon + timedelta(days=2)) == 1  # échéance
    assert all("Procédure" not in m.text for m in sender.sent)  # aucune donnée dans le mail
    with app_engine.connect() as c:
        kinds = (
            c.execute(
                text(
                    "SELECT kind FROM jini.vault_reading_notices "
                    "WHERE request_id = :r ORDER BY kind"
                ),
                {"r": second},
            )
            .scalars()
            .all()
        )
        assert kinds == ["overdue", "remind"]
        c.rollback()
        for statement in (
            "UPDATE jini.vault_reading_confirmations SET confirmed_at = now()",
            "DELETE FROM jini.vault_reading_targets",
        ):
            try:
                c.execute(text(statement))
            except Exception as error:
                assert "permission denied" in str(error)
                c.rollback()
            else:
                raise AssertionError(statement)
