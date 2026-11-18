"""Documents remplis par Jini (§6.H, RG-28) : procès-verbal généré depuis une décision,
« PROVISOIRE » tant que le modèle n'est pas validé, versions publiées par le Président seul.
Noms inventés."""

import uuid
from typing import Any

from sqlalchemy import Engine, text

from .capital_support import Team, _code
from .test_files import store as store
from .test_lot_cloture_pouvoirs import _decision, _get, _post


def _pdf(team: Team, sub: str, file_id: str, migrator_engine: Engine, store: Any) -> bytes:
    with migrator_engine.connect() as c:
        key = c.execute(
            text("SELECT storage_key FROM jini.files WHERE id = :f"), {"f": file_id}
        ).scalar_one()
    return bytes(store.get(key))


def test_minutes_are_generated_provisional_then_validated(
    team: Team, store: Any, migrator_engine: Engine
) -> None:
    decision = _decision(
        team, team.president, form="assembly", grounds="Ouverture d'une agence"
    ).json()
    body = {"key": "decision_minutes", "source_id": decision["id"]}
    assert _post(team, team.employee, "/api/documents/generate", body).status_code == 403
    generated = _post(team, team.president, "/api/documents/generate", body)
    assert generated.status_code == 201, generated.text
    assert generated.json()["provisional"] is True
    pdf = _pdf(team, team.president, generated.json()["file_id"], migrator_engine, store)
    assert pdf.startswith(b"%PDF-") and b"PROVISOIRE" in pdf
    assert b"Ouverture d'une agence" in pdf  # motifs repris
    # Version validée : citée par une décision ; le document n'a plus de filigrane.
    templates = _get(team, team.president, "/api/documents/templates").json()["templates"]
    minutes = next(t for t in templates if t["key"] == "decision_minutes")
    assert minutes["version"] == 0 and minutes["validated"] is False
    publish = {
        "key": "decision_minutes",
        "body": minutes["body"],
        "rationale": "Relu par le conseil",
        "decision_id": decision["id"],
    }
    assert _post(team, team.finance, "/api/documents/templates", publish).status_code == 403
    published = _post(team, team.president, "/api/documents/templates", publish)
    assert published.status_code == 200 and published.json()["validated"] is True
    again = _post(team, team.president, "/api/documents/generate", body).json()
    assert b"PROVISOIRE" not in _pdf(team, team.president, again["file_id"], migrator_engine, store)


def test_templates_refuse_unknown_variables_and_sources(team: Team, store: Any) -> None:
    bad = {
        "key": "share_transfer_act",
        "body": "Le salaire est {{ salaire }} pour cet acte de cession.",
        "rationale": "Essai",
    }
    assert _code(_post(team, team.president, "/api/documents/templates", bad)) == "template_invalid"
    missing = {"key": "share_transfer_act", "source_id": str(uuid.uuid4())}
    assert _code(_post(team, team.president, "/api/documents/generate", missing)) == (
        "source_not_found"
    )
