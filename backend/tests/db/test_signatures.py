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
from jini.signatures import certificate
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
    code = re.search(r"code pour signer un document dans Jini : ([0-9]{6})", mails.sent[0].text)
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
    scribble = client.post(path, json={**body, "drawing": [[[2.0, 0.5]]]}, headers=csrf)
    assert scribble.status_code == 422
    done = client.post(
        path,
        json={
            **body,
            "values": {ids["Mention"]: "Lu et approuvé", ids["Fait à"]: "Libreville"},
            "drawing": [[[0.1, 0.5], [0.4, 0.2], [0.8, 0.6]]],
        },
        headers=csrf,
    )
    assert done.status_code == 200 and done.json()["status"] == "completed", done.text
    links = client.post(f"/api/signatures/{sent['id']}/result", headers=csrf).json()
    sealed = client.get(links["document_url"]).content
    pages = int(PdfFileReader(BytesIO(sealed)).root["/Pages"]["/Count"])
    # Une page de signatures dessinées et une page des valeurs saisies.
    assert pages == int(PdfFileReader(BytesIO(CONTRACT)).root["/Pages"]["/Count"]) + 2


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


def test_values_and_drawing_are_written_where_the_sender_placed_them(
    team: Team, store: Any, application: Any, app_engine: Engine
) -> None:
    """Porteur, 18/11/2026 : « placer des champs dans un endroit précis sur le PDF »."""
    from io import BytesIO

    from pyhanko.pdf_utils.reader import PdfFileReader

    _sender(application)
    employee = team.user_id(app_engine, team.employee)
    box = {"page": 0, "x": 0.1, "y": 0.2, "width": 0.4, "height": 0.04}
    outside = {**box, "page": 7}
    bad = _send(team, team.finance, [{"user_id": employee, "signature_box": outside}])
    assert _code(bad) == "signature_placement_invalid"
    sent = _send(
        team,
        team.finance,
        [
            {
                "user_id": employee,
                "fields": [
                    {"label": "Fait à", "kind": "text", "placement": box},
                    {
                        "label": "Date",
                        "kind": "signing_date",
                        "placement": {**box, "y": 0.5},
                    },
                ],
                "signature_box": {**box, "y": 0.3, "height": 0.1},
            }
        ],
    ).json()
    client, csrf = team.as_(team.employee)
    mine = client.get("/api/signatures").json()["to_sign"][0]
    done = client.post(
        f"/api/signatures/{sent['id']}/sign",
        json={
            "consent": True,
            "document_sha256": sent["document_sha256"],
            "values": {mine["my_fields"][0]["id"]: "Libreville"},
            "drawing": [[[0.1, 0.5], [0.9, 0.5]]],
        },
        headers=csrf,
    )
    assert done.json()["status"] == "completed", done.text
    links = client.post(f"/api/signatures/{sent['id']}/result", headers=csrf).json()
    sealed = client.get(links["document_url"]).content
    # Tout est placé : aucune page ajoutée, la valeur est écrite sur la page d'origine.
    pages = int(PdfFileReader(BytesIO(sealed)).root["/Pages"]["/Count"])
    assert pages == int(PdfFileReader(BytesIO(CONTRACT)).root["/Pages"]["/Count"])
    assert b"Libreville" in sealed
    # La date de signature est écrite par Jini, sans saisie (format jj/mm/aaaa).
    assert re.search(rb"\(\d{2}/\d{2}/\d{4}\) Tj", sealed)


def test_sender_fields_are_written_before_anyone_signs(
    team: Team, store: Any, application: Any, app_engine: Engine
) -> None:
    """Porteur, 18/11/2026 : des champs que l'émetteur remplit lui-même, si besoin."""
    from io import BytesIO

    from pyhanko.pdf_utils.reader import PdfFileReader

    _sender(application)
    employee = team.user_id(app_engine, team.employee)
    signer = [{"user_id": employee}]
    box = {"page": 0, "x": 0.1, "y": 0.6, "width": 0.4, "height": 0.04}
    wrong = [{"label": "Téléphone", "kind": "phone", "value": "pas un numéro"}]
    assert _code(_send(team, team.finance, signer, sender_fields=wrong)) == (
        "signature_values_invalid"
    )
    fields = [
        {
            "label": "Adresse",
            "kind": "address",
            "value": "Quartier Louis, Libreville",
            "placement": box,
        },
        {"label": "Référence", "kind": "id_number", "value": "BAIL-2026/07"},
        {"label": "Date", "kind": "signing_date", "placement": {**box, "y": 0.7}},
    ]
    sent = _send(team, team.finance, signer, sender_fields=fields)
    assert sent.status_code == 201, sent.text
    with Session(app_engine) as db:
        row = db.get(SignatureRequest, uuid.UUID(sent.json()["id"]))
        assert row is not None
        stored = db.get(StoredFile, row.file_id)
        assert stored is not None
        filled = store.get(stored.storage_key)
    # Le document à signer contient déjà les valeurs : placées, ou sur une page ajoutée.
    assert hashlib.sha256(filled).hexdigest() == sent.json()["document_sha256"]
    assert b"Quartier Louis, Libreville" in filled and b"BAIL-2026/07" in filled
    pages = int(PdfFileReader(BytesIO(filled)).root["/Pages"]["/Count"])
    assert pages == int(PdfFileReader(BytesIO(CONTRACT)).root["/Pages"]["/Count"]) + 1
