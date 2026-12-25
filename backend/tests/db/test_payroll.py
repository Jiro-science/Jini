"""Paie et modèles (§6.H, §6.J, RG-25 à RG-28) : parcours complet et périmètre. Noms inventés."""

import io
import uuid
from typing import Any

import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import Engine, text

from jini.files.storage import MemoryFileStore
from jini.mail import MemorySender
from jini.signatures import certificate

from .capital_support import Team, _code, _register
from .login_support import _sign_in
from .test_files import _upload
from .test_files import store as store

PDF = certificate.render(["Fiche fictive"])
MONTH = "2026-12"


@pytest.fixture(autouse=True)
def ready(
    application: Any, store: MemoryFileStore, monkeypatch: Any, team: Team, migrator_engine: Engine
) -> list[bytes]:
    """Conversion simulée (garde les DOCX reçus), mails en mémoire, fiches des personnes."""
    received: list[bytes] = []

    def convert(_settings: Any, data: bytes, _kind: Any) -> bytes:
        received.append(data)
        return PDF

    monkeypatch.setattr("jini.documents.routes.convert", convert)
    application.state.mail_sender = MemorySender(application.state.settings)
    with migrator_engine.begin() as c:
        for sub, given in ((team.employee, "Eli"), (team.finance, "Fia"), (team.president, "Pia")):
            c.execute(
                text(
                    "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                    "SELECT id, :g, 'Fictif', :m FROM jini.users WHERE idp_subject = :s"
                ),
                {"g": given, "m": f"{given.lower()}@example.org", "s": sub},
            )
    return received


def _call(team: Team, sub: str, method: str, path: str, body: Any = None) -> Any:
    client, csrf = team.as_(sub)
    return client.request(method, path, json=body, headers=csrf)


def _file(team: Team, sub: str, name: str, data: bytes) -> str:
    client, csrf = team.as_(sub)
    sent = _upload(client, csrf["X-CSRF-Token"], name, data)
    assert sent.status_code == 201, sent.text
    return str(sent.json()["id"])


def _text(data: bytes) -> str:
    doc = Document(io.BytesIO(data))
    cells = [c.text for t in doc.tables for r in t.rows for c in r.cells]
    return "\n".join([p.text for p in doc.paragraphs] + cells)


def _contract(team: Team, engine: Engine) -> str:
    user = team.user_id(engine, team.employee)
    body = {
        "user_id": user,
        "job_title": "Développeur",
        "contract_type": "permanent",
        "hired_on": "2026-03-01",
        "base_salary_xaf": "400000",
        "rationale": "Embauche",
    }
    assert _call(team, team.finance, "POST", "/api/payroll/contracts", body).status_code == 201
    return user


def _accountant(team: Team, net: int = 390000) -> str:
    """Le comptable remplit le classeur de Jini et ajoute une colonne."""
    exported = _call(team, team.finance, "POST", "/api/payroll/export", {"period": MONTH})
    assert exported.status_code == 200, exported.text
    book = load_workbook(io.BytesIO(exported.content))
    sheet = book["Paie"]
    assert sheet["B4"].value == "Eli Fictif" and sheet["F4"].value == 50000
    sheet["K4"], sheet["L4"], sheet["M4"] = 450000, 60000, net
    sheet["N3"], sheet["N4"] = "CNSS", 60000
    out = io.BytesIO()
    book.save(out)
    return _file(team, team.finance, "paie.xlsx", out.getvalue())


def test_payroll_from_the_contract_to_the_payslip(
    team: Team, app_engine: Engine, application: Any, ready: list[bytes]
) -> None:
    user = _contract(team, app_engine)
    item = {"user_id": user, "period": MONTH, "kind": "bonus", "quantity": "50000"}
    path = "/api/payroll/items"
    assert _call(team, team.finance, "POST", path, item).status_code == 422  # pourquoi obligatoire
    # De janvier 2025 à douze mois d'avance (ADR-0057), en écriture comme en lecture.
    for month in ("2024-12", "2099-01"):
        outside = {**item, "period": month, "rationale": "Prime de lancement"}
        refused = _call(team, team.finance, "POST", path, outside)
        assert refused.status_code == 422 and _code(refused) == "period_out_of_range"
        for read in ("/api/payroll", "/api/payroll/mass"):
            shown = _call(team, team.finance, "GET", f"{read}?period={month}")
            assert shown.status_code == 422 and _code(shown) == "period_out_of_range"
    assert _call(team, team.finance, "GET", "/api/payroll?period=2025-01").status_code == 200
    cents = {**item, "quantity": "10.55", "rationale": "Prime de lancement"}
    refused = _call(team, team.finance, "POST", path, cents)
    assert refused.status_code == 422 and _code(refused) == "amount_centimes"
    half_day = {**cents, "kind": "leave", "quantity": "0.5"}
    leave = _call(team, team.finance, "POST", path, half_day)
    assert leave.status_code == 201
    undo = f"{path}/{leave.json()['id']}/cancel"
    assert _call(team, team.finance, "POST", undo, {"rationale": "Essai"}).status_code == 200
    for _ in range(2):
        added = _call(team, team.finance, "POST", path, {**item, "rationale": "Prime de lancement"})
        assert added.status_code == 201, added.text
    cancel = f"{path}/{added.json()['id']}/cancel"
    reason = {"rationale": "Saisie deux fois"}
    assert _call(team, team.president, "POST", cancel, reason).status_code == 200
    assert _call(team, team.president, "POST", cancel, reason).status_code == 409

    wrong = {"period": MONTH, "file_id": _accountant(team, net=1)}
    shown = _call(team, team.finance, "POST", "/api/payroll/import/preview", wrong).json()
    assert shown["ready"] is False and "net ne correspond" in shown["rows"][0]["problems"][0]
    refused = _call(team, team.finance, "POST", "/api/payroll/import/commit", wrong)
    assert _code(refused) == "payroll_not_ready" and ready == []

    good = {"period": MONTH, "file_id": _accountant(team)}
    other = {**good, "period": "2026-11"}
    shown = _call(team, team.finance, "POST", "/api/payroll/import/preview", other).json()
    assert shown["ready"] is False and "décembre 2026" in shown["problem"]
    shown = _call(team, team.finance, "POST", "/api/payroll/import/preview", good).json()
    assert shown["ready"] is True and shown["absent"] == []
    assert shown["rows"][0]["lines"] == [{"label": "CNSS", "amount": "60000"}]
    done = _call(team, team.finance, "POST", "/api/payroll/import/commit", good)
    assert done.json() == {"payslips": 1}, done.text
    written = _text(ready[0]).replace(chr(0xA0), " ")
    for expected in ("Décembre 2026", "Eli Fictif", "450 000 XAF", "390 000 XAF", "CNSS", "Primes"):
        assert expected in written
    # L'employé est prévenu, sans aucun montant.
    mail = application.state.mail_sender.sent[-1]
    assert mail.recipients == ("eli@example.org",) and "390" not in mail.text

    again = _call(team, team.finance, "POST", "/api/payroll/import/commit", good)
    assert _code(again) == "payslip_exists"
    corrected = {**good, "rationale": "Erreur de taux"}
    assert _call(team, team.finance, "POST", "/api/payroll/import/commit", corrected).is_success
    mine = _call(team, team.employee, "GET", "/api/payslips").json()["payslips"]
    assert [p["rectification"] for p in mine] == [True, False]  # l'ancienne reste visible


def test_an_outside_shareholder_is_not_listed_for_payroll(
    team: Team, app_engine: Engine, migrator_engine: Engine
) -> None:
    """Il investit, il n'est pas salarié : pas de « contrat à saisir » pour lui."""
    associate = team.user_id(app_engine, team.associate)
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "VALUES (:u, 'Asa', 'Fictif', 'asa@example.org')"
            ),
            {"u": associate},
        )

    def listed() -> set[str]:
        view = _call(team, team.finance, "GET", f"/api/payroll?period={MONTH}").json()
        return {e["user_id"] for e in view["employees"]}

    assert associate in listed()
    _register(team, app_engine, team.associate, "external_shareholder")
    assert associate not in listed()
    assert team.user_id(app_engine, team.employee) in listed()


def test_only_the_employee_the_president_and_finance_open_a_payslip(
    team: Team, app_engine: Engine, client: TestClient
) -> None:
    user = team.user_id(app_engine, team.employee)
    body = {
        "period": MONTH,
        "user_id": user,
        "file_id": _file(team, team.finance, "fiche.pdf", PDF),
    }
    payslip = _call(team, team.finance, "POST", "/api/payroll/payslips", body).json()["id"]
    link = f"/api/payslips/{payslip}/link"
    for sub in (team.employee, team.president, team.finance):
        url = _call(team, sub, "POST", link).json()["url"]
        # Un lien ne sert qu'à sa personne, une fois.
        assert _call(team, team.founder, "GET", url).status_code == 404
        assert _call(team, sub, "GET", url).content == PDF
        assert _call(team, sub, "GET", url).status_code == 404
    for sub in (team.founder, team.associate):
        assert _call(team, sub, "POST", link).status_code == 404
        assert _call(team, sub, "GET", "/api/payslips").json()["payslips"] == []
        assert _call(team, sub, "GET", f"/api/payroll?period={MONTH}").status_code == 403
        assert _call(team, sub, "GET", "/api/templates").status_code == 403
    assert _call(team, team.employee, "GET", f"/api/payroll?period={MONTH}").status_code == 403
    assert client.get("/api/payslips").status_code == 401
    assert client.get(f"/api/payroll?period={MONTH}").status_code == 401
    assert client.get("/api/templates").status_code == 401
    # Le fichier de la fiche ne s'ouvre pas non plus par un autre module.
    assert (
        _call(team, team.president, "POST", f"/api/files/{body['file_id']}/link").status_code == 404
    )


def test_finance_without_a_passkey_opens_no_other_payslip(
    team: Team, app_engine: Engine, client: TestClient
) -> None:
    body = {
        "period": MONTH,
        "user_id": team.user_id(app_engine, team.employee),
        "file_id": _file(team, team.finance, "fiche.pdf", PDF),
    }
    payslip = _call(team, team.finance, "POST", "/api/payroll/payslips", body).json()["id"]
    _sign_in(client, team.idp, team.finance, claims={"amr": ["pwd", "otp", "mfa"]})
    csrf = client.get("/api/auth/session").json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf}
    assert client.post(f"/api/payslips/{payslip}/link", headers=headers).status_code == 404


def test_payroll_tables_are_append_only(app_engine: Engine) -> None:
    for table in ("employment_contracts", "payroll_items", "payslips", "template_versions"):
        for verb in ("DELETE FROM jini.{}", "UPDATE jini.{} SET id = id"):
            statement = verb.format(table)
            with pytest.raises(Exception, match="permission denied"), app_engine.begin() as c:
                c.execute(text(statement))


def test_a_document_is_provisional_until_the_president_validates(
    team: Team, ready: list[bytes], monkeypatch: Any
) -> None:
    marked: list[str] = []

    def watermark(pdf: bytes, label: str) -> bytes:
        marked.append(label)
        return pdf

    monkeypatch.setattr("jini.documents.routes.watermark", watermark)
    templates = _call(team, team.finance, "GET", "/api/templates").json()
    assert templates["representative"] == "Pia Fictif" and templates["can_validate"] is False
    model = next(t for t in templates["templates"] if t["code"] == "recu_paiement")
    assert (model["version"], model["status"]) == (0, "provisional")
    values = {f["name"]: f"valeur {f['name']}" for f in model["fields"]}
    path = "/api/templates/recu_paiement/documents"
    body = {"title": "Reçu de test", "values": values}
    short = {**body, "values": {**values, "ville": " "}}
    assert _code(_call(team, team.finance, "POST", path, short)) == "template_values"
    extra = {**body, "values": {**values, "autre": "x"}}
    assert _code(_call(team, team.finance, "POST", path, extra)) == "template_values"
    assert _call(team, team.finance, "POST", path, body).json()["name"] == "Reçu de test.pdf"
    assert marked == ["PROVISOIRE, à valider"] and "valeur nom_payeur" in _text(ready[0])

    check = {"version": 0, "rationale": "Relu avec le conseil"}
    validate = "/api/templates/recu_paiement/validate"
    assert _call(team, team.finance, "POST", validate, check).status_code == 403
    done = _call(team, team.president, "POST", validate, check).json()
    assert (done["version"], done["status"]) == (1, "validated")
    assert _code(_call(team, team.president, "POST", validate, check)) == "template_changed"
    assert _call(team, team.finance, "POST", path, body).status_code == 201
    assert len(marked) == 1  # plus de filigrane

    # La version suivante repart provisoire.
    doc = Document()
    doc.add_paragraph("Reçu de {{ nom_payeur }}")
    out = io.BytesIO()
    doc.save(out)
    new = {
        "file_id": _file(team, team.finance, "recu.docx", out.getvalue()),
        "code": "recu_paiement",
        "name": "Reçu simple",
        "rationale": "Plus court",
    }
    added = _call(team, team.finance, "POST", "/api/templates", new).json()
    assert (added["version"], added["status"]) == (2, "provisional")
    assert [f["name"] for f in added["fields"]] == ["nom_payeur"]


def test_the_payslip_template_keeps_its_lines(team: Team) -> None:
    doc = Document()
    doc.add_paragraph("Net : {{ montant_net }}")
    out = io.BytesIO()
    doc.save(out)
    new = {
        "file_id": _file(team, team.finance, "fiche.docx", out.getvalue()),
        "code": "bulletin_paie",
        "name": "Fiche",
        "rationale": "Essai",
    }
    assert _code(_call(team, team.finance, "POST", "/api/templates", new)) == "template_refused"
    path = "/api/templates/bulletin_paie/documents"
    made = _call(team, team.finance, "POST", path, {"title": "Fiche", "values": {}})
    assert _code(made) == "template_payslip"


def test_the_payroll_mass_shows_the_total_and_each_department(
    team: Team, migrator_engine: Engine, client: TestClient
) -> None:
    """Masse salariale (porteur 22/12/2026) : la direction, la finance et les fondateurs ; le
    total et chaque pôle, même d'une personne ; ni nom ni poste."""
    with migrator_engine.begin() as c:
        ops = c.execute(
            text("INSERT INTO jini.departments (code, name) VALUES (:code, :code) RETURNING id"),
            {"code": f"ops-{uuid.uuid4().hex[:8]}"},
        ).scalar_one()
    for sub, salary, department in (
        (team.employee, 400000, ops),
        (team.finance, 500000, ops),
        (team.president, 600000, None),
    ):
        body = {
            "user_id": team.user_id(migrator_engine, sub),
            "job_title": "Poste fictif",
            "department_id": str(department) if department else None,
            "contract_type": "permanent",
            "hired_on": "2026-01-01",
            "base_salary_xaf": str(salary),
            "rationale": "Embauche",
        }
        assert _call(team, team.finance, "POST", "/api/payroll/contracts", body).status_code == 201

    path = f"/api/payroll/mass?period={MONTH}"
    for sub in (team.founder, team.president, team.finance):
        seen = _call(team, sub, "GET", path)
        assert seen.status_code == 200, seen.text
        mass = seen.json()
        assert mass["headcount"] == 3 and mass["total_xaf"] == "1500000.00"
        # Opérations détaillé ; le Président, sans pôle, seul dans « Autres pôles ».
        groups = [(g["headcount"], g["total_xaf"]) for g in mass["groups"]]
        assert groups == [(2, "900000.00"), (1, "600000.00")]
        assert mass["groups"][1]["name"] == "Autres pôles"
        assert all(
            set(g) == {"department_id", "name", "headcount", "total_xaf", "budget_xaf"}
            for g in mass["groups"]
        )
        assert "Fictif" not in seen.text and "Poste fictif" not in seen.text

    # Ni un employé, ni un associé extérieur (porteur, 22/12/2026).
    assert _call(team, team.employee, "GET", path).status_code == 403
    assert _call(team, team.associate, "GET", path).status_code == 403
    assert client.get(path).status_code == 401
    assert _call(team, team.founder, "GET", "/api/payroll/mass?period=2026-13").status_code == 422


def test_finance_drops_the_month_payslips_at_once(
    team: Team, migrator_engine: Engine, client: TestClient
) -> None:
    """Dépôt groupé (#170) : Jini propose d'après le nom du fichier, la finance confirme, tout
    part ensemble ou rien ne part."""
    eli, pia = (team.user_id(migrator_engine, s) for s in (team.employee, team.president))
    names = ["Fiche Eli Fictif 2026-12.pdf", "fictif_pia.pdf", "scan001.pdf"]
    matched = _call(team, team.finance, "POST", "/api/payroll/payslips/match", {"filenames": names})
    assert matched.status_code == 200, matched.text
    assert [line["user_id"] for line in matched.json()["lines"]] == [eli, pia, None]

    first, second = (_file(team, team.finance, n, PDF) for n in names[:2])
    foreign = _file(team, team.employee, "eli.pdf", PDF)

    def batch(lines: list[dict[str, str]]) -> Any:
        body = {"period": MONTH, "lines": lines}
        return _call(team, team.finance, "POST", "/api/payroll/payslips/batch", body)

    # Le fichier d'un autre, ou une personne deux fois : refus, et rien n'est déposé.
    assert (
        batch(
            [{"user_id": eli, "file_id": first}, {"user_id": pia, "file_id": foreign}]
        ).status_code
        == 404
    )
    refused = batch([{"user_id": eli, "file_id": first}, {"user_id": eli, "file_id": second}])
    assert refused.status_code == 422 and _code(refused) == "payslip_person_twice"
    with migrator_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM jini.payslips")).scalar_one() == 0

    done = batch([{"user_id": eli, "file_id": first}, {"user_id": pia, "file_id": second}])
    assert done.status_code == 201 and done.json() == {"payslips": 2}
    mine = _call(team, team.employee, "GET", "/api/payslips").json()
    assert len(mine["payslips"]) == 1

    # Une seconde fiche pour Eli sans pourquoi : refusée, la rectificative exige un pourquoi.
    again = _file(team, team.finance, "eli bis.pdf", PDF)
    assert batch([{"user_id": eli, "file_id": again}]).status_code == 409

    for path in ("/api/payroll/payslips/match", "/api/payroll/payslips/batch"):
        assert _call(team, team.employee, "POST", path, {}).status_code == 403
        assert client.post(path, json={}).status_code in (401, 403)


def test_sensitive_payroll_actions_need_a_recent_authentication(
    team: Team, migrator_engine: Engine
) -> None:
    """Audit F7 : contrat, classeur complet et import des fiches demandent une authentification
    de moins de 15 minutes."""
    client, csrf = team.as_(team.finance)
    team.clock.advance(minutes=16)
    body = {
        "user_id": team.user_id(migrator_engine, team.employee),
        "job_title": "Poste fictif",
        "contract_type": "permanent",
        "hired_on": "2026-01-01",
        "base_salary_xaf": "400000",
        "rationale": "Embauche",
    }
    for path, payload in (
        ("/api/payroll/contracts", body),
        ("/api/payroll/export", {"period": MONTH}),
        ("/api/payroll/import/commit", {"period": MONTH, "rows": []}),
    ):
        refused = client.post(path, json=payload, headers=csrf)
        assert refused.status_code == 403, path
        assert refused.json()["detail"]["code"] == "reauthentication_required", path
