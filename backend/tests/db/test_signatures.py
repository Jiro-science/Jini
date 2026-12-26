"""Signature électronique (§6.H) : parcours complet interne puis externe, scellement, copies,
vérification publique ; refus, annulation, ordre, périmètre, ajout seul. Noms inventés."""

import hashlib
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from jini.files.models import StoredFile
from jini.mail import MemorySender
from jini.signatures import certificate, service
from jini.signatures.models import SignatureRequest

from .capital_support import Team, _code
from .test_files import _upload
from .test_files import store as store

EXPIRES = (datetime.now(UTC) + timedelta(days=10)).isoformat()
# Un vrai PDF (l'échantillon des fichiers n'est qu'un en-tête) : il doit pouvoir être scellé.
CONTRACT = certificate.render(["Contrat de prestation fictif", "Article 1 : objet."])


def _pdf(team: Team, sub: str) -> str:
    client, csrf = team.as_(sub)
    response = _upload(client, csrf["X-CSRF-Token"], "contrat.pdf", CONTRACT)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _send(team: Team, sub: str, signers: list[dict[str, Any]], **extra: Any) -> Any:
    client, csrf = team.as_(sub)
    body = {
        "title": "Contrat de prestation",
        "file_id": _pdf(team, sub),
        "expires_at": EXPIRES,
        "signers": signers,
        **extra,
    }
    return client.post("/api/signatures", json=body, headers=csrf)


def _sender(application: Any) -> MemorySender:
    sender = MemorySender(application.state.settings)
    application.state.mail_sender = sender
    return sender


def test_signatures_need_a_session(client: TestClient) -> None:
    assert client.get("/api/signatures").status_code == 401
    assert client.post("/api/signatures", json={}).status_code in (401, 403)
    assert client.get("/api/sign/inconnu").status_code == 404
    assert client.get("/api/verify/0000-0000-0000-0000").status_code == 404


def test_internal_then_external_signature_end_to_end(
    team: Team, store: Any, application: Any, app_engine: Engine
) -> None:
    mails = _sender(application)
    employee = team.user_id(app_engine, team.employee)
    signers = [{"user_id": employee}, {"email": "ext@example.org", "name": "Ana Externe"}]
    assert _send(team, team.employee, signers).status_code == 403  # envoi : Président, finance
    sent = _send(team, team.finance, signers)
    assert sent.status_code == 201, sent.text
    request = sent.json()
    digest = request["document_sha256"]
    invitation = next(m for m in mails.sent if "ext@example.org" in m.recipients)
    token = re.search(r"/signer/([A-Za-z0-9_-]+)", invitation.text).group(1)  # type: ignore[union-attr]

    public = TestClient(application, base_url="https://jini.test")

    # La demande est dans « À faire pour moi » de l'employé, et de lui seul.
    def waiting(sub: str) -> list[str]:
        client, _ = team.as_(sub)
        tasks = client.get("/api/todo").json()["tasks"]
        return [t["resource_id"] for t in tasks if t["kind"] == "signature"]

    assert waiting(team.employee) == [request["id"]]
    assert waiting(team.finance) == []
    # Chacun son tour : l'externe attend l'employé.
    assert public.get(f"/api/sign/{token}").json()["my_status"] == "waiting"
    assert public.post(f"/api/sign/{token}/code").status_code == 409

    client, csrf = team.as_(team.employee)
    path = f"/api/signatures/{request['id']}"
    changed = client.post(
        f"{path}/sign", json={"consent": True, "document_sha256": "0" * 64}, headers=csrf
    )
    assert _code(changed) == "signature_document_changed"
    signed = client.post(
        f"{path}/sign", json={"consent": True, "document_sha256": digest}, headers=csrf
    )
    assert signed.status_code == 200 and signed.json()["status"] == "in_progress"
    assert (
        client.post(
            f"{path}/sign", json={"consent": True, "document_sha256": digest}, headers=csrf
        ).status_code
        == 403
    )  # pas deux fois

    # L'externe : code par mail, un mauvais essai compte, le bon signe.
    mails.sent.clear()
    assert public.post(f"/api/sign/{token}/code").status_code == 200
    code = re.search(r"code pour signer un document dans Jini : ([0-9]{6})", mails.sent[0].text)
    assert code is not None
    wrong = "000000" if code.group(1) != "000000" else "111111"
    bad = public.post(
        f"/api/sign/{token}/sign", json={"code": wrong, "consent": True, "document_sha256": digest}
    )
    assert _code(bad) == "signature_code_invalid"
    mails.sent.clear()
    done = public.post(
        f"/api/sign/{token}/sign",
        json={"code": code.group(1), "consent": True, "document_sha256": digest},
    )
    assert done.status_code == 200 and done.json()["status"] == "completed", done.text

    # Clôture : scellé, copies jointes, vérification publique.
    copies = [m for m in mails.sent if m.attachments]
    assert {r for m in copies for r in m.recipients} >= {"ext@example.org"}
    assert all(a.content.startswith(b"%PDF-") for m in copies for a in m.attachments)
    listed = client.get("/api/signatures").json()["to_sign"][0]
    assert listed["status"] == "completed" and listed["sealed"] is True
    code_public = listed["verification_code"]
    verified = public.get(f"/api/verify/{code_public}")
    assert verified.status_code == 200 and verified.json()["sealed"] is True
    assert [s["status"] for s in verified.json()["signers"]] == ["signed", "signed"]
    links = client.post(f"{path}/result", headers=csrf).json()
    pdf = client.get(links["document_url"])
    assert pdf.status_code == 200 and b"/ByteRange" in pdf.content  # signature PAdES
    with app_engine.connect() as c:
        kinds = (
            c.execute(
                text("SELECT kind FROM jini.signature_events WHERE request_id = :r ORDER BY seq"),
                {"r": request["id"]},
            )
            .scalars()
            .all()
        )
        anchors = c.execute(
            text("SELECT count(*) FROM jini.anchor_requests WHERE reason = 'signature.signed'")
        ).scalar_one()
    assert kinds[0] == "sent" and kinds[-2:] == ["completed", "sealed"]
    assert kinds.count("signed") == 2 and anchors >= 2


def test_decline_cancel_and_scope(
    team: Team, store: Any, application: Any, app_engine: Engine
) -> None:
    _sender(application)
    employee = team.user_id(app_engine, team.employee)
    first = _send(team, team.finance, [{"user_id": employee}]).json()
    # Hors du périmètre : un associé ne voit ni ne lit la demande.
    other, other_csrf = team.as_(team.associate)
    assert other.get("/api/signatures").json() == {"sent": [], "to_sign": [], "can_send": False}
    assert (
        other.post(f"/api/signatures/{first['id']}/document", headers=other_csrf).status_code == 404
    )
    client, csrf = team.as_(team.employee)
    refused = client.post(
        f"/api/signatures/{first['id']}/decline", json={"reason": "x"}, headers=csrf
    )
    assert refused.status_code == 422  # motif obligatoire
    declined = client.post(
        f"/api/signatures/{first['id']}/decline", json={"reason": "Montant erroné"}, headers=csrf
    )
    assert declined.json()["status"] == "declined"
    second = _send(team, team.finance, [{"user_id": employee}]).json()
    assert (
        client.post(
            f"/api/signatures/{second['id']}/cancel", json={"reason": "Erreur"}, headers=csrf
        ).status_code
        == 403
    )  # seul l'émetteur annule
    finance, finance_csrf = team.as_(team.finance)
    cancelled = finance.post(
        f"/api/signatures/{second['id']}/cancel", json={"reason": "Doublon"}, headers=finance_csrf
    )
    assert cancelled.json()["status"] == "cancelled"


def test_signatures_are_append_only(
    team: Team, store: Any, application: Any, app_engine: Engine
) -> None:
    _sender(application)
    employee = team.user_id(app_engine, team.employee)
    _send(team, team.finance, [{"user_id": employee}])
    with app_engine.connect() as c:
        for statement in (
            "UPDATE jini.signature_events SET kind = 'signed'",
            "DELETE FROM jini.signature_requests",
        ):
            try:
                c.execute(text(statement))
            except Exception as error:
                assert "permission denied" in str(error)
                c.rollback()
            else:
                raise AssertionError(statement)


def test_signers_fill_fields_engraved_before_the_seal(
    team: Team, store: Any, application: Any, app_engine: Engine
) -> None:
    """Porteur, 18/11/2026 : « déposer des documents, les remplir et les signer »."""
    from io import BytesIO

    from pyhanko.pdf_utils.reader import PdfFileReader

    _sender(application)
    employee = team.user_id(app_engine, team.employee)
    fields = [
        {"label": "Mention", "kind": "mention", "expected": "Lu et approuvé"},
        {"label": "Fait à", "kind": "text"},
    ]
    bad = _send(
        team, team.finance, [{"user_id": employee, "fields": [{"label": "M", "kind": "mention"}]}]
    )
    assert _code(bad) == "signature_field_invalid"
    sent = _send(team, team.finance, [{"user_id": employee, "fields": fields}]).json()
    client, csrf = team.as_(team.employee)
    mine = client.get("/api/signatures").json()["to_sign"][0]
    ids = {f["label"]: f["id"] for f in mine["my_fields"]}
    path = f"/api/signatures/{sent['id']}/sign"
    body = {"consent": True, "document_sha256": sent["document_sha256"]}
    wrong = client.post(
        path,
        json={**body, "values": {ids["Mention"]: "Lu", ids["Fait à"]: "Libreville"}},
        headers=csrf,
    )
    assert _code(wrong) == "signature_values_invalid"
    done = client.post(
        path,
        json={**body, "values": {ids["Mention"]: "Lu et approuvé", ids["Fait à"]: "Libreville"}},
        headers=csrf,
    )
    assert done.status_code == 200 and done.json()["status"] == "completed", done.text
    links = client.post(f"/api/signatures/{sent['id']}/result", headers=csrf).json()
    sealed = client.get(links["document_url"]).content
    pages = int(PdfFileReader(BytesIO(sealed)).root["/Pages"]["/Count"])
    assert pages == int(PdfFileReader(BytesIO(CONTRACT)).root["/Pages"]["/Count"]) + 1


DRAWING = "100,200 300,80 500,300 800,120"


def test_placed_fields_are_engraved_on_the_document(
    team: Team, store: Any, application: Any, app_engine: Engine
) -> None:
    """ADR-0047 : la signature dessinée et les champs posés sont sur la page, sans page ajoutée."""
    from jini.signatures.stamp import page_count

    _sender(application)
    employee = team.user_id(app_engine, team.employee)

    def fields(page: int) -> list[dict[str, Any]]:
        place = {"page": page, "x": 0.1, "y": 0.8, "width": 0.3, "height": 0.08}
        return [{"label": "Signature", "kind": "signature", "place": place}]

    missing = _send(team, team.finance, [{"user_id": employee, "fields": fields(9)}])
    assert _code(missing) == "signature_field_invalid"
    sent = _send(team, team.finance, [{"user_id": employee, "fields": fields(1)}]).json()
    client, csrf = team.as_(team.employee)
    field = client.get("/api/signatures").json()["to_sign"][0]["my_fields"][0]
    assert field["place"] == {"page": 1, "x": 0.1, "y": 0.8, "width": 0.3, "height": 0.08}
    path = f"/api/signatures/{sent['id']}/sign"
    body = {"consent": True, "document_sha256": sent["document_sha256"]}
    forged = client.post(path, json={**body, "values": {field["id"]: "Q (x) Tj"}}, headers=csrf)
    assert _code(forged) == "signature_values_invalid"
    done = client.post(path, json={**body, "values": {field["id"]: DRAWING}}, headers=csrf)
    assert done.status_code == 200 and done.json()["status"] == "completed", done.text
    links = client.post(f"/api/signatures/{sent['id']}/result", headers=csrf).json()
    sealed = client.get(links["document_url"]).content
    assert page_count(sealed) == page_count(CONTRACT)
    assert b"Sign" in sealed and len(sealed) > len(CONTRACT)


def test_each_step_shows_the_signatures_already_there(
    team: Team, store: Any, application: Any, app_engine: Engine, monkeypatch: Any
) -> None:
    """ADR-0067 : chacun lit le document avec les signatures déjà posées, avant de signer comme
    après, émetteur et personne extérieure compris ; jamais une personne étrangère."""
    from jini.signatures.stamp import stamp, watermark

    mails = _sender(application)

    def fields(y: float) -> list[dict[str, Any]]:
        place = {"page": 1, "x": 0.1, "y": y, "width": 0.3, "height": 0.08}
        return [{"label": "Signature", "kind": "signature", "place": place}]

    first, second = team.employee, team.president
    signers = [
        {"user_id": team.user_id(app_engine, first), "fields": fields(0.4)},
        {"user_id": team.user_id(app_engine, second), "fields": fields(0.6)},
        {"email": "ext@example.org", "name": "Ana Externe", "fields": fields(0.8)},
    ]
    sent = _send(team, team.finance, signers, sequential=False)
    assert sent.status_code == 201, sent.text
    request = sent.json()
    path = f"/api/signatures/{request['id']}"
    invitation = next(m for m in mails.sent if "ext@example.org" in m.recipients)
    found = re.search(r"/signer/([A-Za-z0-9_-]+)", invitation.text)
    assert found is not None
    public = TestClient(application, base_url="https://jini.test")
    outside = f"/api/sign/{found.group(1)}/document"

    def link(sub: str) -> str:
        client, csrf = team.as_(sub)
        response = client.post(f"{path}/document", headers=csrf)
        assert response.status_code == 200, response.text
        return str(response.json()["url"])

    def read(sub: str) -> bytes:
        response = team.as_(sub)[0].get(link(sub))
        assert response.status_code == 200, response.text
        return bytes(response.content)

    def sign(sub: str) -> Any:
        client, csrf = team.as_(sub)
        field = client.get("/api/signatures").json()["to_sign"][0]["my_fields"][0]["id"]
        body = {
            "consent": True,
            "document_sha256": request["document_sha256"],
            "values": {field: DRAWING},
        }
        return client.post(f"{path}/sign", json=body, headers=csrf)

    def expected(count: int) -> bytes:
        """L'original, les `count` signatures posées, et rien d'autre."""
        with Session(app_engine) as db:
            state = service.state_of(db, db.get_one(SignatureRequest, uuid.UUID(request["id"])))
            marks = service.marks(db, state)
        assert len(marks) == count
        return stamp(CONTRACT, marks)

    def same(found: bytes, wanted: bytes) -> bool:
        """Même document : l'identifiant et la date du fichier changent à chaque écriture."""
        return found != CONTRACT and abs(len(found) - len(wanted)) < 50

    # Personne n'a signé : l'original, à l'octet près, et la copie n'existe pas.
    before = link(first)
    assert before.startswith("/api/signatures/download/")
    client, _ = team.as_(first)
    assert client.get(f"{path}/download/{before.rsplit('/', 1)[-1]}").status_code == 404
    assert client.get(before).content == CONTRACT
    assert public.get(outside).content == CONTRACT

    # La suivante lit la première signature, sans filigrane, avant de signer.
    assert sign(first).json()["status"] == "in_progress"
    one = expected(1)
    assert same(read(second), one) and same(public.get(outside).content, one)
    # Qui a signé, et l'émetteur, suivent l'avancement : « EN ATTENTE ».
    for sub in (first, team.finance):
        assert same(read(sub), watermark(one, "EN ATTENTE"))

    # Deux signatures : tout le monde voit les deux.
    assert sign(second).json()["status"] == "in_progress"
    two = expected(2)
    assert len(two) > len(one) + 50
    assert same(public.get(outside).content, two)
    for sub in (first, second, team.finance):
        assert same(read(sub), watermark(two, "EN ATTENTE"))

    # Le lien : à sa personne, une seule fois, pour cette demande.
    mine = link(first)
    assert mine.startswith(f"{path}/download/")
    assert team.as_(second)[0].get(mine).status_code == 404
    assert team.as_(team.founder)[0].get(mine).status_code == 404
    assert public.get(mine).status_code == 401
    client, csrf = team.as_(first)
    assert client.get(mine).status_code == 200
    assert client.get(mine).status_code == 404
    other = _send(team, team.finance, [{"user_id": signers[0]["user_id"]}]).json()
    client, csrf = team.as_(first)
    foreign = client.post(f"/api/signatures/{other['id']}/document", headers=csrf)
    stranger = foreign.json()["url"].rsplit("/", 1)[-1]
    assert client.get(f"{path}/download/{stranger}").status_code == 404

    # Une gravure impossible n'empêche pas de lire ce que l'on signe.
    def broken(*_: Any) -> bytes:
        raise ValueError("PDF inattendu")

    with monkeypatch.context() as patch:
        patch.setattr(service, "engrave", broken)
        assert public.get(outside).content == CONTRACT

    # La demande annulée : plus de copie en cours, l'original seulement.
    late = link(first)
    client, csrf = team.as_(team.finance)
    cancelled = client.post(f"{path}/cancel", json={"reason": "Erreur de version"}, headers=csrf)
    assert cancelled.status_code == 200, cancelled.text
    assert team.as_(first)[0].get(late).status_code == 404
    assert read(first) == CONTRACT


def test_nothing_is_written_for_someone_who_has_not_signed(
    team: Team, store: Any, application: Any, app_engine: Engine
) -> None:
    """Une case sans place, à deux : « non coché » ne s'écrit pas au nom de qui n'a pas signé."""
    _sender(application)
    box = [{"label": "Accord", "kind": "checkbox", "required": False}]
    ids = [team.user_id(app_engine, sub) for sub in (team.employee, team.president)]
    signers = [{"user_id": uid, "fields": box} for uid in ids]
    request = _send(team, team.finance, signers).json()
    client, csrf = team.as_(team.employee)
    field = client.get("/api/signatures").json()["to_sign"][0]["my_fields"][0]["id"]
    body = {
        "consent": True,
        "document_sha256": request["document_sha256"],
        "values": {field: "oui"},
    }
    signed = client.post(f"/api/signatures/{request['id']}/sign", json=body, headers=csrf)
    assert signed.status_code == 200, signed.text
    with Session(app_engine) as db:
        state = service.state_of(db, db.get_one(SignatureRequest, uuid.UUID(request["id"])))
        lines = service.value_lines(db, state, only_unplaced=True)
    assert len(lines) == 2 and lines[1].endswith("coché") and "non" not in lines[1]


def test_a_word_file_becomes_a_pdf_to_sign(
    team: Team, store: Any, application: Any, monkeypatch: Any
) -> None:
    import file_samples as samples
    import httpx2 as httpx

    client, csrf = team.as_(team.finance)
    word = _upload(client, csrf["X-CSRF-Token"], "contrat.docx", samples.DOCX).json()
    path = f"/api/signatures/prepare/{word['id']}"
    assert _code(client.post(path, headers=csrf)) == "conversion_unavailable"

    sent: list[dict[str, Any]] = []

    def post(url: str, **options: Any) -> httpx.Response:
        sent.append({"url": url, "name": options["files"]["files"][0]})
        return httpx.Response(200, content=CONTRACT)

    monkeypatch.setattr("jini.signatures.convert.httpx.post", post)
    monkeypatch.setattr(application.state.settings, "gotenberg_url", "http://gotenberg:3000")
    client, csrf = team.as_(team.finance)
    ready = client.post(path, headers=csrf)
    assert ready.status_code == 200, ready.text
    assert ready.json()["kind"] == "pdf" and ready.json()["name"] == "contrat.pdf"
    # Le nom d'origine, parfois parlant, ne part pas vers le service de conversion.
    assert sent == [
        {"url": "http://gotenberg:3000/forms/libreoffice/convert", "name": "document.docx"}
    ]
    # Le fichier d'un autre reste introuvable, et l'envoi est réservé.
    president, other = team.as_(team.president)
    assert president.post(path, headers=other).status_code == 404
    employee, employee_csrf = team.as_(team.employee)
    assert employee.post(path, headers=employee_csrf).status_code == 403


def test_daily_follow_up_reminds_then_reports_expiry(
    team: Team, store: Any, application: Any, app_engine: Engine, migrator_engine: Engine
) -> None:
    from jini.signatures.jobs import follow_up

    mails = _sender(application)
    employee = team.user_id(app_engine, team.employee)
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO jini.person_profiles (user_id, given_name, family_name, email) "
                "SELECT id, 'Eli', 'Fictif', 'eli@example.org' FROM jini.users "
                "WHERE idp_subject = :s"
            ),
            {"s": team.employee},
        )
    sent = _send(team, team.finance, [{"user_id": employee}]).json()
    expires = datetime.fromisoformat(sent["expires_at"])
    settings = application.state.settings
    mails.sent.clear()
    assert follow_up(app_engine, settings, mails, expires - timedelta(days=5), 2) == 0  # trop tôt
    assert follow_up(app_engine, settings, mails, expires - timedelta(days=1), 2) == 1  # relance
    assert follow_up(app_engine, settings, mails, expires - timedelta(hours=12), 2) == 0  # une fois
    assert any("eli@example.org" in m.recipients for m in mails.sent)
    assert follow_up(app_engine, settings, mails, expires + timedelta(hours=1), 2) == 1  # expirée
    assert follow_up(app_engine, settings, mails, expires + timedelta(days=1), 2) == 0


PLACE = {"page": 1, "x": 0.1, "y": 0.6, "width": 0.5, "height": 0.04}


def _texts(pdf: bytes) -> bytes:
    """Contenu de la première page, décompressé."""
    from io import BytesIO

    from pyhanko.pdf_utils import generic
    from pyhanko.pdf_utils.reader import PdfFileReader

    page = PdfFileReader(BytesIO(pdf), strict=False).find_page_for_modification(0)[0].get_object()
    contents = page["/Contents"]
    parts = contents if isinstance(contents, generic.ArrayObject) else [contents]
    return b"\n".join(part.get_object().data for part in parts)


def test_jini_writes_the_date_and_checks_each_kind(
    team: Team, store: Any, application: Any, app_engine: Engine
) -> None:
    _sender(application)
    employee = team.user_id(app_engine, team.employee)
    fields = [
        {"label": "Date", "kind": "signing_date", "place": PLACE},
        {"label": "Prix", "kind": "amount", "place": {**PLACE, "y": 0.7}},
    ]
    sent = _send(team, team.finance, [{"user_id": employee, "fields": fields}]).json()
    client, csrf = team.as_(team.employee)
    ids = {
        f["label"]: f["id"] for f in client.get("/api/signatures").json()["to_sign"][0]["my_fields"]
    }
    path = f"/api/signatures/{sent['id']}/sign"
    body = {"consent": True, "document_sha256": sent["document_sha256"]}
    for values in (
        {ids["Prix"]: "douze"},
        {ids["Prix"]: "12,50"},
        # La date est écrite par Jini : personne ne la choisit.
        {ids["Prix"]: "1500", ids["Date"]: "01/01/2020"},
    ):
        refused = client.post(path, json={**body, "values": values}, headers=csrf)
        assert _code(refused) == "signature_values_invalid"
    done = client.post(path, json={**body, "values": {ids["Prix"]: "1 500"}}, headers=csrf)
    assert done.status_code == 200, done.text
    links = client.post(f"/api/signatures/{sent['id']}/result", headers=csrf).json()
    written = _texts(client.get(links["document_url"]).content)
    assert b"1 500 FCFA \\(mille cinq cents francs CFA\\)" in written
    assert re.search(rb"\(\d{2}/\d{2}/\d{4}\) Tj", written)


def test_sender_fields_are_written_before_anyone_signs(
    team: Team, store: Any, application: Any, app_engine: Engine
) -> None:
    """Porteur, 18/11/2026 : des champs que l'émetteur remplit lui-même, si besoin."""
    _sender(application)
    signer = [{"user_id": team.user_id(app_engine, team.employee)}]

    def send(**field: Any) -> Any:
        item = {"label": "Champ", "place": PLACE, **field}
        return _send(team, team.finance, signer, sender_fields=[item])

    assert _code(send(kind="phone", value="pas un numéro")) == "signature_values_invalid"
    assert _code(send(kind="signature", value=DRAWING)) == "signature_field_invalid"
    far = send(kind="text", value="x", place={**PLACE, "page": 9})
    assert _code(far) == "signature_field_invalid"
    sent = send(kind="address", value="Quartier Louis, Libreville")
    assert sent.status_code == 201, sent.text
    with Session(app_engine) as db:
        row = db.get_one(SignatureRequest, uuid.UUID(sent.json()["id"]))
        filled = store.get(db.get_one(StoredFile, row.file_id).storage_key)
    # Chacun signe l'empreinte du document qui contient déjà ces valeurs.
    assert hashlib.sha256(filled).hexdigest() == sent.json()["document_sha256"]
    assert b"Quartier Louis, Libreville" in _texts(filled)


def test_a_link_from_another_module_opens_nothing_here(team: Team, store: Any) -> None:
    """Audit F1 : le téléchargement de la signature ne sert que les documents d'une demande où
    la personne est partie, jamais un lien émis ailleurs (fichiers, dépenses…)."""
    file_id = _pdf(team, team.finance)
    client, csrf = team.as_(team.finance)
    link = client.post(f"/api/files/{file_id}/link", headers=csrf)
    assert link.status_code == 200, link.text
    token = link.json()["url"].rsplit("/", 1)[-1]
    assert client.get(f"/api/signatures/download/{token}").status_code == 404
