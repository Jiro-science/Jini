"""Certificat de preuve d'une signature (SPEC §6.H) : un PDF texte, sans dépendance.

Quelques lignes valent mieux qu'une bibliothèque (CLAUDE.md, dépendances) : le certificat est un
PDF 1.4 d'une ou plusieurs pages en Helvetica, encodé en WinAnsi (accents français compris). Il
reprend, pour chaque signataire, la date, la méthode d'identification et les empreintes ; il ne
contient ni adresse IP ni appareil (au journal d'audit seulement).
"""

from collections.abc import Iterable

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


def render(lines: Iterable[str]) -> bytes:
    """PDF des lignes données (titre en première ligne, en gras)."""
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
        content = [b"BT", b"14 TL", b"50 790 Td"]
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
