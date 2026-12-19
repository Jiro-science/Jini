"""Gravure des champs sur le document (§6.H) : place, page tournée, tracé, refus."""

from io import BytesIO

import pytest
from pyhanko.pdf_utils import generic
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.reader import PdfFileReader

from jini.policies.signatures import Place, valid_drawing, valid_place
from jini.signatures import certificate
from jini.signatures.stamp import Mark, page_count, stamp

PDF = certificate.render([f"Ligne {i}" for i in range(60)])  # deux pages
DRAWING = "100,200 300,80 500,300 800,120;820,60 830,70"


def _rotated(angle: int) -> bytes:
    writer = IncrementalPdfFileWriter(BytesIO(PDF))
    page = writer.find_page_for_modification(0)[0]
    page.get_object()[generic.NameObject("/Rotate")] = generic.NumberObject(angle)
    writer.mark_update(page)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _contents(pdf: bytes, page: int) -> bytes:
    kid = PdfFileReader(BytesIO(pdf)).root["/Pages"]["/Kids"][page - 1]
    contents = kid["/Contents"]
    streams = contents if isinstance(contents, generic.ArrayObject) else [contents]
    return b"\n".join(s.get_object().data for s in streams)


def test_each_mark_lands_on_its_page_and_the_text_stays() -> None:
    marks = [
        Mark(Place(2, 0.1, 0.8, 0.3, 0.08), "signature", DRAWING, "Signé par Ana (Externe)"),
        Mark(Place(1, 0.5, 0.5, 0.2, 0.03), "text", "Libreville"),
        Mark(Place(1, 0.5, 0.6, 0.03, 0.02), "checkbox", "oui"),
    ]
    result = stamp(PDF, marks)
    assert result.startswith(PDF)  # écriture incrémentale : l'original est intact
    first, second = _contents(result, 1), _contents(result, 2)
    assert b"(Ligne 3)" in first and b"(Libreville)" in first
    assert b"Ana \\(Externe\\)" in second and b"Libreville" not in second
    assert page_count(result) == 2


@pytest.mark.parametrize(
    ("angle", "matrix"),
    [
        (0, b"1.000 0.000 0.000 1.000 0.000 0.000 cm"),
        (90, b"0.000 1.000 -1.000 0.000 595.000 0.000 cm"),
        (180, b"-1.000 0.000 0.000 -1.000 595.000 842.000 cm"),
        (270, b"0.000 -1.000 1.000 0.000 0.000 842.000 cm"),
    ],
)
def test_a_rotated_page_is_engraved_as_it_is_seen(angle: int, matrix: bytes) -> None:
    mark = Mark(Place(1, 0.1, 0.1, 0.3, 0.05), "text", "Vu")
    assert matrix in _contents(stamp(_rotated(angle), [mark]), 1)


def test_a_missing_page_is_refused() -> None:
    with pytest.raises(ValueError):
        stamp(PDF, [Mark(Place(3, 0.1, 0.1, 0.2, 0.05), "text", "x")])


@pytest.mark.parametrize(
    ("place", "ok"),
    [
        (Place(1, 0, 0, 1, 1), True),
        (Place(3, 0.1, 0.1, 0.2, 0.1), False),
        (Place(0, 0.1, 0.1, 0.2, 0.1), False),
        (Place(1, 0.9, 0.1, 0.2, 0.1), False),
        (Place(1, 0.1, 0.1, 0.0, 0.1), False),
    ],
)
def test_places(place: Place, ok: bool) -> None:
    assert (valid_place(place, 2) is None) is ok


@pytest.mark.parametrize(
    ("drawing", "ok"),
    [
        (DRAWING, True),
        ("1,1", False),  # un point
        ("10,10 11,11 12,12 13,13", False),  # trop petit pour une signature
        ("100,200 300,900 500,300 800,120", False),  # hors du cadre
        ("100,200 300,80 ET Q (x) Tj 1,1", False),  # opérateurs PDF
        ("", False),
        (" ".join(["100,100 900,300"] * 600), False),  # trop long
    ],
)
def test_drawings(drawing: str, ok: bool) -> None:
    assert valid_drawing(drawing) is ok
