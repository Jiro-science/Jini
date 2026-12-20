"""Modèles Word (§6.H, ADR-0048) : champs lus, remplis, et tout le reste refusé."""

import io

import pytest
from docx import Document

from jini.documents import engine
from jini.documents.builtin import BUILTINS, PAYSLIP, build


def _docx(*paragraphs: str) -> bytes:
    doc = Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _text(data: bytes) -> str:
    doc = Document(io.BytesIO(data))
    cells = [c.text for t in doc.tables for r in t.rows for c in r.cells]
    return "\n".join([p.text for p in doc.paragraphs] + cells)


@pytest.mark.parametrize("code", [b.code for b in BUILTINS])
def test_every_starter_template_fills_completely(code: str) -> None:
    fields, looped = engine.read_fields(build(code))
    assert looped is (code == PAYSLIP)
    values = {f.name: f"[{f.name}]" for f in fields}
    text = _text(engine.fill(build(code), values, [("Prime <test>", "10 000 XAF")]))
    assert "{{" not in text and "{%" not in text
    assert all(v in text for v in values.values())
    assert ("Prime <test>" in text) is looped


def test_a_value_is_written_as_text_never_as_markup_or_template() -> None:
    template = _docx("Bonjour {{ nom_employe }}.")
    nasty = "A & B <w:p/> {{ 7*7 }}"
    assert _text(engine.fill(template, {"nom_employe": nasty})) == f"Bonjour {nasty}."


def test_fields_get_a_label_and_a_kind_from_their_name() -> None:
    fields, _ = engine.read_fields(
        _docx("{{ date_debut }} {{ montant_total }} {{ ville_naissance }}")
    )
    assert [(f.label, f.kind) for f in fields] == [
        ("Date de début", "date"),
        ("Prix total", "amount"),
        ("Ville naissance", "text"),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Aucun champ",
        "{{ nom",
        "{{ Nom Employe }}",
        "{{ 7 * 7 }}",
        "{{ nom.__class__ }}",
        "{{ range(10) }}",
        "{{ nom|upper }}",
        "{{ ''.__class__.__mro__ }}",
        "{% if nom_employe %}x{% endif %}",
        "{% for i in autre %}{{ i }}{% endfor %}",
        "{% for i in range(999999999) %}x{% endfor %}",
        "{% set x = 1 %}{{ x }}",
        "{% for l in lignes %}{{ l.secret }}{% endfor %}",
    ],
)
def test_anything_but_a_plain_field_is_refused(text: str) -> None:
    with pytest.raises(engine.TemplateRefusedError):
        engine.read_fields(_docx(text))


def test_a_template_hidden_in_the_properties_is_refused() -> None:
    doc = Document()
    doc.add_paragraph("{{ nom_employe }}")
    doc.core_properties.title = "{{ 7*7 }}"
    out = io.BytesIO()
    doc.save(out)
    with pytest.raises(engine.TemplateRefusedError):
        engine.read_fields(out.getvalue())


def test_a_broken_file_is_refused() -> None:
    with pytest.raises(engine.TemplateRefusedError):
        engine.read_fields(b"PK pas un document")
