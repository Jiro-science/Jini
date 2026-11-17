"""Vérificateur autonome hors du serveur (ADR-0025) : sans base, à partir d'un export."""

import hashlib
import json
from pathlib import Path

import pytest

from jini.config import Settings
from jini.integrity.hashing import canonical as jini_canonical
from jini.integrity.offline import GENESIS, canonical, check_chains, main


def _export(count: int, chain: str = "audit") -> list[str]:
    lines, previous = [], GENESIS
    for sequence in range(1, count + 1):
        fields = {"chain": chain, "sequence": sequence, "previous_hash": previous, "action": "x"}
        digest = hashlib.sha256(canonical(fields)).hexdigest()
        lines.append(json.dumps({"fields": fields, "hash": digest}))
        previous = digest
    return lines


def _tamper(lines: list[str], index: int, **changes: object) -> list[str]:
    entry = json.loads(lines[index])
    entry["fields"].update(changes)
    return [*lines[:index], json.dumps(entry), *lines[index + 1 :]]


def test_same_canonical_form_as_jini() -> None:
    fields = {"b": [1, None], "a": "é", "c": {"z": 1, "y": 2}}
    assert canonical(fields) == jini_canonical(fields)


def test_intact_export() -> None:
    hashes, problems = check_chains(_export(3))
    assert problems == [] and sorted(hashes["audit"]) == [1, 2, 3]


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (_tamper(_export(3), 1, action="y"), "chaîne audit : n°2 modifiée (empreinte recalculée)"),
        (_export(3)[:1] + _export(3)[2:], "chaîne audit : n°3 au lieu de n°2"),
        (_tamper(_export(2), 1, previous_hash="00" * 32), "n°2 non liée à l'entrée précédente"),
        (["pas du json"], "ligne 1 illisible"),
    ],
    ids=["modifiee", "supprimee", "deliee", "illisible"],
)
def test_detects_tampering(lines: list[str], expected: str) -> None:
    _, problems = check_chains(lines)
    assert any(expected in p for p in problems)


def test_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lines = _export(2)
    export = tmp_path / "chaines.jsonl"
    export.write_text("\n".join(lines), encoding="utf-8")
    head = json.loads(lines[-1])["hash"]

    assert main([str(export), "--anchor", f"audit:2:{head}"]) == 0
    assert "RÉSULTAT : intègre" in capsys.readouterr().out
    # Sans ancrage : une réécriture complète resterait invisible, donc pas « intègre ».
    assert main([str(export)]) == 1
    assert main([str(export), "--anchor", f"audit:2:{'ab' * 32}"]) == 1
    anchors = tmp_path / "ancrages"
    anchors.mkdir()
    (anchors / "a.json").write_text(
        json.dumps({"chains": [{"chain": "audit", "sequence": 3, "hash": head}]}), encoding="utf-8"
    )
    assert main([str(export), "--anchors-dir", str(anchors)]) == 1
    assert "entrée ancrée n°3 absente" in capsys.readouterr().out


@pytest.mark.parametrize("endpoint", [None, "http://storage:9000"])
@pytest.mark.parametrize("environment", ["staging", "production"])
def test_worker_requires_https_anchor_storage_on_a_server(
    environment: str, endpoint: str | None
) -> None:
    """Sur un serveur, le worker refuse de démarrer sans bucket d'ancrage en https (D13)."""
    settings = Settings(
        environment=environment,  # type: ignore[arg-type]
        smtp_host="smtp.example.com",
        app_url="https://app.example.com",
        oidc_issuer="https://auth.example.com",
        anchor_s3_endpoint=endpoint,
    )
    with pytest.raises(RuntimeError):
        settings.require_anchor_storage()


def test_anchor_storage_optional_locally() -> None:
    Settings(environment="local").require_anchor_storage()
    Settings(
        environment="production",
        smtp_host="smtp.example.com",
        app_url="https://app.example.com",
        oidc_issuer="https://auth.example.com",
        anchor_s3_endpoint="https://compte.eu.r2.cloudflarestorage.com",
    ).require_anchor_storage()
