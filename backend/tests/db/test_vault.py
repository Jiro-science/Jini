"""Coffre-fort documentaire (§6.F) : ajout par la finance et le Président, confidentialité,
pièce d'identité réservée aux fondateurs, versions, lien temporaire audité, échéances, ajout
seul. Noms inventés."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import file_samples as samples
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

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


def test_documents_follow_their_confidentiality(team: Team, store: Any) -> None:
    for title, level in (
        ("Statuts à jour", "all"),
        ("Pacte d'associés", "management_and_shareholders"),
        ("Contrat de bail", "management"),
    ):
        added = _add(
            team,
            team.finance,
            title=title,
            category="contract",
            confidentiality=level,
            file_id=_file(team, team.finance),
        )
        assert added.status_code == 201, added.text
    # Au-dessus de ses droits : la finance ne range pas un document réservé aux fondateurs.
    refused = _add(
        team,
        team.finance,
        title="Secret",
        category="contract",
        confidentiality="founders",
        file_id=_file(team, team.finance),
    )
    assert _code(refused) == "vault_add_refused"
    assert _titles(team, team.employee) == {"Statuts à jour"}
    # RG-02 : sans action effective, l'associé n'a pas encore sa qualité ; le niveau
    # « direction et associés » est couvert par test_policies_vault.py.
    assert _titles(team, team.associate) == {"Statuts à jour"}
    assert _titles(team, team.founder) == {"Statuts à jour", "Pacte d'associés", "Contrat de bail"}
    # Un employé n'ajoute rien, même avec son propre fichier.
    own = _file(team, team.employee)
    assert (
        _code(
            _add(
                team,
                team.employee,
                title="Facture",
                category="other",
                confidentiality="all",
                file_id=own,
            )
        )
        == "vault_add_refused"
    )


def test_identity_documents_stay_with_founders(
    team: Team, store: Any, assign: Any, migrator_engine: Engine
) -> None:
    from jini.identity.roles import Capacity

    assign(team.president, capacity=Capacity.FOUNDER)
    body = {"title": "Pièce du Président", "category": "official_id"}
    wide = _add(
        team,
        team.president,
        **body,
        confidentiality="management",
        file_id=_file(team, team.president),
    )
    assert _code(wide) == "vault_add_refused"
    ok = _add(
        team,
        team.president,
        **body,
        confidentiality="founders",
        file_id=_file(team, team.president),
    )
    assert ok.status_code == 201, ok.text
    assert "Pièce du Président" not in _titles(team, team.finance)
    # La base refuse aussi, même si le code se trompait.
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
                confidentiality="all",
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
        confidentiality="all",
        file_id=_file(team, team.finance),
    ).json()
    second = _add(
        team,
        team.finance,
        title="Assurance 2027",
        category="insurance",
        confidentiality="all",
        file_id=_file(team, team.finance),
        replaces_id=first["id"],
    )
    assert second.status_code == 201, second.text
    again = _add(
        team,
        team.finance,
        title="Doublon",
        category="insurance",
        confidentiality="all",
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
        confidentiality="management",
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
    soon = date.today() + timedelta(days=10)
    added = _add(
        team,
        team.finance,
        title="Assurance flotte",
        category="insurance",
        confidentiality="all",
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


def test_the_vault_is_append_only(team: Team, store: Any, app_engine: Engine) -> None:
    _add(
        team,
        team.finance,
        title="Statuts",
        category="statutes",
        confidentiality="all",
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
