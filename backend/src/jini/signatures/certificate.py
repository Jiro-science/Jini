"""Certificat de preuve d'une signature (SPEC §6.H) : un PDF texte, sans dépendance.

Quelques lignes valent mieux qu'une bibliothèque (CLAUDE.md, dépendances) : le certificat est un
PDF 1.4 d'une ou plusieurs pages en Helvetica, encodé en WinAnsi (accents français compris). Il
reprend, pour chaque signataire, la date, la méthode d'identification et les empreintes ; il ne
contient ni adresse IP ni appareil (au journal d'audit seulement).
"""

from collections.abc import Iterable
from dataclasses import dataclass

PAGE_LINES = 48
_WIDTH, _HEIGHT = 595, 842  # A4 en points


def _escape(line: str) -> bytes:
    raw = line.encode("cp1252", errors="replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _wrap(lines: Iterable[str], width: int = 92) -> list[str]:
    result: list[str] = []
    for line in lines:
        while len(line) > width:
            cut = line.rfind(" ", 0, width)
            cut = cut if cut > 0 else width
            result.append(line[:cut])
            line = "  " + line[cut:].lstrip()
        result.append(line)
    return result


def render(lines: Iterable[str], watermark: str | None = None) -> bytes:
    """PDF des lignes données (titre en première ligne, en gras). `watermark` : texte gris
    en diagonale sur chaque page (« PROVISOIRE, à valider », RG-28)."""
    wrapped = _wrap(lines)
    pages = [wrapped[i : i + PAGE_LINES] for i in range(0, len(wrapped), PAGE_LINES)] or [[]]
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",  # Pages, rempli ensuite
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]
    kids = []
    for number, page in enumerate(pages):
        content = []
        if watermark:
            # Filigrane en diagonale (45°), gris clair, sous le texte.
            content += [
                b"q 0.82 g BT /F2 54 Tf 0.7071 0.7071 -0.7071 0.7071 120 230 Tm ("
                + _escape(watermark)
                + b") Tj ET Q"
            ]
        content += [b"BT", b"14 TL", b"50 790 Td"]
        for index, line in enumerate(page):
            font = b"/F2 13" if number == 0 and index == 0 else b"/F1 10"
            content.append(font + b" Tf (" + _escape(line) + b") Tj T*")
        content.append(b"ET")
        stream = b"\n".join(content)
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content_ref = len(objects)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
            b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents %d 0 R >>"
            % (_WIDTH, _HEIGHT, content_ref)
        )
        kids.append(len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kids),
        len(kids),
    )
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % index + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


def append_page(pdf: bytes, lines: Iterable[str]) -> bytes:
    """Ajoute à un PDF existant une page de texte (valeurs saisies par les signataires), par
    écriture incrémentale : les pages d'origine restent intactes. Le scellement vient ensuite."""
    from io import BytesIO

    from pyhanko.pdf_utils import generic
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter

    name = generic.NameObject
    writer = IncrementalPdfFileWriter(BytesIO(pdf), strict=False)
    regular = writer.add_object(
        generic.DictionaryObject(
            {
                name("/Type"): name("/Font"),
                name("/Subtype"): name("/Type1"),
                name("/BaseFont"): name("/Helvetica"),
                name("/Encoding"): name("/WinAnsiEncoding"),
            }
        )
    )
    wrapped = _wrap(lines)[:PAGE_LINES]
    content = [b"BT", b"14 TL", b"50 790 Td"]
    for line in wrapped:
        content.append(b"/F1 10 Tf (" + _escape(line) + b") Tj T*")
    content.append(b"ET")
    stream = writer.add_object(generic.StreamObject(stream_data=b"\n".join(content)))
    page = generic.DictionaryObject(
        {
            name("/Type"): name("/Page"),
            name("/MediaBox"): generic.ArrayObject(
                [generic.NumberObject(v) for v in (0, 0, _WIDTH, _HEIGHT)]
            ),
            name("/Resources"): generic.DictionaryObject(
                {name("/Font"): generic.DictionaryObject({name("/F1"): regular})}
            ),
            name("/Contents"): stream,
        }
    )
    writer.insert_page(page)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def append_signatures_page(
    pdf: bytes, title: str, entries: list[tuple[str, str, list[list[list[float]]]]]
) -> bytes:
    """Ajoute une page « signatures » : pour chaque signataire, son nom, sa date et sa signature
    dessinée, redessinée en vecteurs (aucune image, aucune dépendance)."""
    from io import BytesIO

    from pyhanko.pdf_utils import generic
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter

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
    ops = [b"BT /F1 13 Tf 50 790 Td (" + _escape(title) + b") Tj ET"]
    box_w, box_h, top = 220.0, 90.0, 750.0
    for index, (who, when, strokes) in enumerate(entries[:6]):
        y = top - index * 120.0
        ops.append(b"BT /F1 10 Tf 50 %.1f Td (" % (y - 4) + _escape(f"{who}, {when}") + b") Tj ET")
        ops.append(b"0.85 G 0.5 w 50 %.1f %.1f %.1f re S" % (y - box_h - 10, box_w, box_h))
        ops.append(b"0 G 1.2 w 1 J 1 j")
        for stroke in strokes:
            points = [(50 + px * box_w, (y - 10) - py * box_h) for px, py in stroke]
            first, *rest = points
            path = [b"%.2f %.2f m" % first] + [b"%.2f %.2f l" % p for p in rest or [first]]
            ops.append(b" ".join(path) + b" S")
    stream = writer.add_object(generic.StreamObject(stream_data=b"\n".join(ops)))
    page = generic.DictionaryObject(
        {
            name("/Type"): name("/Page"),
            name("/MediaBox"): generic.ArrayObject(
                [generic.NumberObject(v) for v in (0, 0, _WIDTH, _HEIGHT)]
            ),
            name("/Resources"): generic.DictionaryObject(
                {name("/Font"): generic.DictionaryObject({name("/F1"): font})}
            ),
            name("/Contents"): stream,
        }
    )
    writer.insert_page(page)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


@dataclass(frozen=True)
class Stamp:
    """Ce qu'on écrit à un emplacement : un texte (valeur saisie) ou des tracés (signature)."""

    page: int
    x: float
    y: float
    width: float
    height: float
    text: str | None = None
    strokes: list[list[list[float]]] | None = None


def stamp_pages(pdf: bytes, stamps: list[Stamp]) -> bytes:
    """Écrit valeurs et signatures dessinées aux emplacements choisis, sur les pages d'origine
    (écriture incrémentale : le contenu d'origine n'est pas modifié, il est complété)."""
    from io import BytesIO

    from pyhanko.pdf_utils import generic
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter

    if not stamps:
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
    by_page: dict[int, list[Stamp]] = {}
    for item in stamps:
        by_page.setdefault(item.page, []).append(item)
    for page_ix, items in sorted(by_page.items()):
        page_ref, _ = writer.find_page_for_modification(page_ix)
        page = page_ref.get_object()
        try:
            llx, lly, urx, ury = (float(v) for v in page["/MediaBox"])
        except (KeyError, TypeError, ValueError):
            llx, lly, urx, ury = 0.0, 0.0, float(_WIDTH), float(_HEIGHT)
        width, height = urx - llx, ury - lly
        ops = [b"q"]
        for item in items:
            left = llx + item.x * width
            top = lly + height - item.y * height
            box_w, box_h = item.width * width, item.height * height
            if item.text is not None:
                size = max(6.0, min(11.0, box_h * 0.7))
                baseline = top - box_h + (box_h - size) / 2 + 1
                ops.append(
                    b"BT /JiniF1 %.1f Tf 0 g %.2f %.2f Td (" % (size, left + 2, baseline)
                    + _escape(item.text)
                    + b") Tj ET"
                )
            for stroke in item.strokes or []:
                points = [(left + px * box_w, top - py * box_h) for px, py in stroke]
                first, *rest = points
                path = [b"%.2f %.2f m" % first] + [b"%.2f %.2f l" % p for p in rest or [first]]
                ops.append(b"0 G 1 w 1 J 1 j " + b" ".join(path) + b" S")
        ops.append(b"Q")
        stream = writer.add_object(generic.StreamObject(stream_data=b"\n".join(ops)))
        writer.add_stream_to_page(
            page_ix,
            stream,
            resources=generic.DictionaryObject(
                {name("/Font"): generic.DictionaryObject({name("/JiniF1"): font})}
            ),
        )
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def page_count(pdf: bytes) -> int:
    from io import BytesIO

    from pyhanko.pdf_utils.reader import PdfFileReader

    return int(PdfFileReader(BytesIO(pdf), strict=False).root["/Pages"]["/Count"])
