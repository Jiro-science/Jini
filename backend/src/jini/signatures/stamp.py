"""Gravure des champs sur le document (SPEC §6.H, ADR-0047), avant le scellement.

Chaque champ a une place : une page et un rectangle en fractions de la page telle qu'on la voit
(origine en haut à gauche). La valeur saisie y est écrite, la signature dessinée y est tracée en
vecteurs, avec le nom et la date. Écriture incrémentale : le contenu d'origine reste intact,
isolé entre « q » et « Q » pour que ses réglages graphiques ne déplacent rien.

Une signature dessinée est une suite de traits « x,y x,y ; … » en entiers, sur un cadre de
`PAD` : jamais une image, donc rien à décoder. Sa forme est vérifiée par `policies.signatures`.
"""

from dataclasses import dataclass
from io import BytesIO

from pyhanko.pdf_utils import generic
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.reader import PdfFileReader

from jini.policies.signatures import PAD, Place, strokes
from jini.signatures.certificate import escape

_FONT = "/JiniF"
_INK = b"0.13 0.36 0.58"  # bleu de Jini, distinct du noir du document
_WIDTH_RATIO = 0.52  # largeur moyenne d'un caractère Helvetica, en part du corps


@dataclass(frozen=True)
class Mark:
    place: Place
    kind: str
    value: str
    caption: str = ""


def page_count(pdf: bytes) -> int:
    return int(PdfFileReader(BytesIO(pdf), strict=False).root["/Pages"]["/Count"])


def _inherited(page: generic.DictionaryObject, key: str) -> generic.PdfObject | None:
    node: generic.DictionaryObject | None = page
    for _ in range(50):
        if node is None:
            return None
        if key in node:
            found: generic.PdfObject = node[key]
            return found
        node = node["/Parent"] if node.get("/Parent") is not None else None
    return None


def _geometry(page: generic.DictionaryObject) -> tuple[float, float, bytes]:
    """Largeur et hauteur de la page vue, et la matrice qui en ramène les points dans la page."""
    raw = _inherited(page, "/CropBox") or _inherited(page, "/MediaBox")
    if not isinstance(raw, generic.ArrayObject) or len(raw) != 4:
        raise ValueError("page sans dimensions")
    a, b, c, d = (float(v) for v in raw)
    x0, x1, y0, y1 = min(a, c), max(a, c), min(b, d), max(b, d)
    rotate = _inherited(page, "/Rotate")
    turn = int(rotate) % 360 if isinstance(rotate, int) else 0
    width, height = x1 - x0, y1 - y0
    matrices = {
        0: (1, 0, 0, 1, x0, y0),
        90: (0, 1, -1, 0, x1, y0),
        180: (-1, 0, 0, -1, x1, y1),
        270: (0, -1, 1, 0, x0, y1),
    }
    if turn not in matrices or width <= 0 or height <= 0:
        raise ValueError("page aux dimensions impossibles")
    matrix = b"%.3f %.3f %.3f %.3f %.3f %.3f cm" % matrices[turn]
    return (height, width, matrix) if turn in (90, 270) else (width, height, matrix)


def _text(x: float, y: float, size: float, value: str) -> bytes:
    return (
        b"BT %s %.2f Tf %.2f %.2f Td (" % (_FONT.encode(), size, x, y) + escape(value) + b") Tj ET"
    )


def _draw(mark: Mark, width: float, height: float) -> bytes:
    w, h = mark.place.width * width, mark.place.height * height
    x, y = mark.place.x * width, height - mark.place.y * height - h
    if mark.kind == "signature":
        caption = min(6.5, h * 0.2)
        room = h - caption - 2
        scale = min(w / PAD[0], room / PAD[1])
        left, top = x + (w - PAD[0] * scale) / 2, y + h
        parts = [_INK + b" RG 1.4 w 1 J 1 j"]
        for stroke in strokes(mark.value):
            for index, (px, py) in enumerate(stroke):
                operator = b"m" if index == 0 else b"l"
                parts.append(b"%.2f %.2f " % (left + px * scale, top - py * scale) + operator)
            if len(stroke) == 1:
                px, py = stroke[0]
                parts.append(b"%.2f %.2f l" % (left + px * scale + 0.1, top - py * scale))
            parts.append(b"S")
        size = min(caption, w / max(1.0, len(mark.caption) * _WIDTH_RATIO))
        parts.append(b"0.35 g " + _text(x, y + 1, size, mark.caption))
        return b"\n".join(parts)
    if mark.kind == "checkbox":
        if mark.value != "oui":
            return b""
        side = min(w, h)
        return _INK + b" RG 1.6 w 1 J 1 j %.2f %.2f m %.2f %.2f l %.2f %.2f l S" % (
            x + side * 0.18,
            y + side * 0.5,
            x + side * 0.42,
            y + side * 0.22,
            x + side * 0.85,
            y + side * 0.82,
        )
    size = min(12.0, h * 0.72, w / max(1.0, len(mark.value) * _WIDTH_RATIO))
    return _INK + b" rg " + _text(x + 1, y + (h - size) / 2 + size * 0.2, size, mark.value)


def stamp(pdf: bytes, marks: list[Mark]) -> bytes:
    """Le document avec ses champs gravés. Lève une erreur si une page n'existe pas."""
    if not marks:
        return pdf
    name = generic.NameObject
    writer = IncrementalPdfFileWriter(BytesIO(pdf), strict=False)
    font = writer.add_object(
        generic.DictionaryObject(
            {
                name("/Type"): name("/Font"),
                name("/Subtype"): name("/Type1"),
                name("/BaseFont"): name("/Helvetica"),
                name("/Encoding"): name("/WinAnsiEncoding"),
            }
        )
    )
    total = page_count(pdf)
    for number in sorted({m.place.page for m in marks}):
        if not 1 <= number <= total:
            raise ValueError("page inexistante")
        page = writer.find_page_for_modification(number - 1)[0].get_object()
        if "/Contents" not in page:
            page[name("/Contents")] = writer.add_object(generic.StreamObject(stream_data=b""))
            writer.update_container(page)
        width, height, matrix = _geometry(page)
        drawn = [_draw(m, width, height) for m in marks if m.place.page == number]
        body = (
            b"\nQ\nq\n" + matrix + b"\n" + b"\n".join(b"q\n" + d + b"\nQ" for d in drawn) + b"\nQ\n"
        )
        before = writer.add_object(generic.StreamObject(stream_data=b"q\n"))
        after = writer.add_object(generic.StreamObject(stream_data=body))
        writer.add_stream_to_page(number - 1, before, prepend=True)
        writer.add_stream_to_page(
            number - 1,
            after,
            resources=generic.DictionaryObject(
                {name("/Font"): generic.DictionaryObject({name(_FONT): font})}
            ),
        )
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def watermark(pdf: bytes, text: str) -> bytes:
    """Le document avec un filigrane en travers de chaque page (RG-28), par-dessus le contenu et
    translucide : il reste visible même sur une page à fond plein."""
    name = generic.NameObject
    writer = IncrementalPdfFileWriter(BytesIO(pdf), strict=False)
    font = writer.add_object(
        generic.DictionaryObject(
            {
                name("/Type"): name("/Font"),
                name("/Subtype"): name("/Type1"),
                name("/BaseFont"): name("/Helvetica-Bold"),
                name("/Encoding"): name("/WinAnsiEncoding"),
            }
        )
    )
    pale = writer.add_object(
        generic.DictionaryObject(
            {name("/Type"): name("/ExtGState"), name("/ca"): generic.FloatObject("0.14")}
        )
    )
    for index in range(page_count(pdf)):
        page = writer.find_page_for_modification(index)[0].get_object()
        width, height, matrix = _geometry(page)
        size = min(width, height) * 1.15 / max(1.0, len(text) * _WIDTH_RATIO)
        half = len(text) * _WIDTH_RATIO * size / 2
        turn = 0.7071
        x, y = width / 2 - half * turn, height / 2 - half * turn
        body = (
            b"\nQ\nq\n%s\n/JiniW gs 0.13 0.36 0.58 rg BT /JiniB %.2f Tf "
            b"%.4f %.4f %.4f %.4f %.2f %.2f Tm ("
            % (matrix, size, turn, turn, -turn, turn, x, y)
            + escape(text)
            + b") Tj ET\nQ\n"
        )
        writer.add_stream_to_page(
            index, writer.add_object(generic.StreamObject(stream_data=b"q\n")), prepend=True
        )
        writer.add_stream_to_page(
            index,
            writer.add_object(generic.StreamObject(stream_data=body)),
            resources=generic.DictionaryObject(
                {
                    name("/Font"): generic.DictionaryObject({name("/JiniB"): font}),
                    name("/ExtGState"): generic.DictionaryObject({name("/JiniW"): pale}),
                }
            ),
        )
    out = BytesIO()
    writer.write(out)
    return out.getvalue()
