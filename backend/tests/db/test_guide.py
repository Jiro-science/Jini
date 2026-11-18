"""Guide et notice (SPEC §4.9, §11.2, #23) : filtrage par les droits réels de la session, notice
lue une fois par version, ajout seul. Noms inventés."""

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .capital_support import Team


def test_the_guide_needs_a_session(client: TestClient) -> None:
    assert client.get("/api/guide").status_code == 401
    assert client.post("/api/guide/notice").status_code in (401, 403)


def test_each_person_sees_only_their_sections(team: Team) -> None:
    employee, _ = team.as_(team.employee)
    finance, _ = team.as_(team.finance)
    mine = {s["id"] for s in employee.get("/api/guide").json()["sections"]}
    theirs = {s["id"] for s in finance.get("/api/guide").json()["sections"]}
    assert "depenses" in mine and "depenses-payer" not in mine
    assert "depenses-payer" in theirs
    tour = finance.get("/api/guide").json()["tour"]
    assert [s["id"] for s in tour][:2] == ["a-faire", "capital-valider"]


def test_the_notice_is_acknowledged_once_per_version(team: Team, migrator_engine: Engine) -> None:
    client, csrf = team.as_(team.associate)
    assert client.get("/api/guide").json()["notice"]["acknowledged"] is False
    assert client.post("/api/guide/notice").status_code == 403  # sans jeton CSRF
    for _ in range(2):
        done = client.post("/api/guide/notice", headers=csrf)
        assert done.status_code == 200, done.text
    assert client.get("/api/guide").json()["notice"]["acknowledged"] is True
    user = team.user_id(migrator_engine, team.associate)
    with migrator_engine.connect() as c:
        rows = c.execute(
            text("SELECT count(*) FROM jini.notice_acknowledgements WHERE user_id = :u"),
            {"u": user},
        ).scalar_one()
        audited = c.execute(
            text(
                "SELECT count(*) FROM jini.audit_events "
                "WHERE action = 'notice.acknowledged' AND actor_id = :u"
            ),
            {"u": user},
        ).scalar_one()
    assert rows == 1 and audited == 1
    # Un autre compte n'a pas lu pour autant.
    other, _ = team.as_(team.employee)
    assert other.get("/api/guide").json()["notice"]["acknowledged"] is False


def test_acknowledgements_are_append_only(team: Team, app_engine: Engine) -> None:
    client, csrf = team.as_(team.employee)
    assert client.post("/api/guide/notice", headers=csrf).status_code == 200
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.notice_acknowledgements SET version = 'x'",
            "DELETE FROM jini.notice_acknowledgements",
        ):
            try:
                c.execute(text(statement))
            except Exception as error:
                assert "permission denied" in str(error)
                c.rollback()
            else:
                raise AssertionError(statement)
