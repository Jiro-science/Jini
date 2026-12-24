"""Actes remplis depuis un registre (§6.H, ADR-0048) : procès-verbal et cession. Noms inventés."""

import io
import uuid
from typing import Any

import pytest
from docx import Document
from sqlalchemy import Engine, text

from jini.files.storage import MemoryFileStore
from jini.signatures import certificate

from .capital_support import Team, _code
from .test_files import store as store
from .test_lot_cloture_pouvoirs import (
    TODAY,
    _act,
    _decision,
    _post,
    _propose,
    _register,
    _subscription,
    make_effective,
    objection_period,
)

PDF = certificate.render(["Acte fictif"])


@pytest.fixture(autouse=True)
def received(monkeypatch: Any, store: MemoryFileStore) -> list[str]:
    """Texte de chaque Word rempli, avant sa conversion (simulée)."""
    found: list[str] = []

    def convert(_settings: Any, data: bytes, _kind: Any) -> bytes:
        doc = Document(io.BytesIO(data))
        cells = [c.text for t in doc.tables for r in t.rows for c in r.cells]
        found.append("\n".join([p.text for p in doc.paragraphs] + cells))
        return PDF

    monkeypatch.setattr("jini.documents.routes.convert", convert)
    return found


def test_minutes_come_from_the_decision(team: Team, received: list[str]) -> None:
    decision = _decision(
        team, team.president, form="assembly", grounds="Ouverture d'une agence"
    ).json()
    path = "/api/templates/proces_verbal/from-register"
    body = {"source_id": decision["id"]}
    assert _post(team, team.employee, path, body).status_code == 403
    assert _post(team, team.founder, path, body).status_code == 403
    made = _post(team, team.finance, path, body)
    assert made.status_code == 201 and made.json()["kind"] == "pdf", made.text
    for expected in ("Assemblée", "assemblée", "Ouverture d'une agence", "[à compléter]"):
        assert expected in received[0]
    unknown = {"source_id": str(uuid.uuid4())}
    assert _code(_post(team, team.finance, path, unknown)) == "source_not_found"
    # Une décision ne remplit pas un acte de cession, ni un modèle sans registre.
    assert _code(_post(team, team.finance, "/api/templates/acte_cession/from-register", body)) == (
        "source_not_found"
    )
    wrong = _post(team, team.finance, "/api/templates/recu_paiement/from-register", body)
    assert _code(wrong) == "template_not_found"


def test_the_deed_repeats_the_register(
    team: Team,
    received: list[str],
    app_engine: Engine,
    migrator_engine: Engine,
    settings: Any,
) -> None:
    seller = _register(team, app_engine, team.founder, "founder")
    buyer = _register(team, app_engine, team.associate, "external_shareholder")
    subscription = _propose(team, _subscription(seller, 100, "1000000")).json()["id"]
    assert _act(team, team.president, subscription, "validate").status_code == 200
    period = objection_period(settings.capital_objection_days)
    make_effective(app_engine, team.clock.now + period.initial, period)
    movement = _propose(
        team,
        {
            "type": "share_transfer",
            "shareholder_id": buyer,
            "from_shareholder_id": seller,
            "shares": 10,
            "currency": "XAF",
            "amount_original": "100000",
            "occurred_on": TODAY.isoformat(),
            "rationale": "Cession entre associés",
        },
    ).json()
    made = _post(
        team,
        team.finance,
        "/api/templates/acte_cession/from-register",
        {"source_id": movement["id"]},
    )
    assert made.status_code == 201, made.text
    assert "10 actions" in received[0] and "prix de 10 000 FCFA par action" in received[0]
    assert "100 000 FCFA (cent mille francs CFA)" in received[0]
    with migrator_engine.connect() as c:
        row = c.execute(
            text("SELECT provisional FROM jini.generated_documents WHERE template_code = :c"),
            {"c": "acte_cession"},
        ).scalar_one()
    assert row is True
