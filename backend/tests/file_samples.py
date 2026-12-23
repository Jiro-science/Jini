"""Échantillons de fichiers pour les tests : admis (liste blanche) et piégés."""

import io
import zipfile

DOCX_TYPES = (
    '<?xml version="1.0"?><Types><Override PartName="/word/document.xml" ContentType='
    '"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
)
XLSX_TYPES = (
    '<?xml version="1.0"?><Types><Override PartName="/xl/workbook.xml" ContentType='
    '"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/></Types>'
)
DOCM_TYPES = DOCX_TYPES.replace(
    "wordprocessingml.document.main+xml", "ms-word.document.macroEnabled.main+xml"
)


def _zip(entries: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


PDF = b"%PDF-1.7\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
JPEG = (
    b"\xff\xd8\xff\xe0\x00\x10JFIF\x00"
    + b"\x00" * 9
    + b"\xff\xda\x00\x02"
    + b"\x00" * 16
    + b"\xff\xd9"
)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"\x00" * 32
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 32
DOCX = _zip({"[Content_Types].xml": DOCX_TYPES, "word/document.xml": "<w:document/>"})
XLSX = _zip({"[Content_Types].xml": XLSX_TYPES, "xl/workbook.xml": "<workbook/>"})

ALLOWED = {
    "releve.pdf": (PDF, "pdf"),
    "recu.jpg": (JPEG, "jpeg"),
    "recu.JPEG": (JPEG, "jpeg"),
    "capture.png": (PNG, "png"),
    "photo.heic": (HEIC, "heic"),
    "contrat.docx": (DOCX, "docx"),
    "budget.xlsx": (XLSX, "xlsx"),
}

# Contenus interdits, chacun sous un nom qui annonce un type admis.
EXECUTABLE = b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
HTML = b"<!doctype html><script>alert(1)</script>"
DOCM = _zip(
    {
        "[Content_Types].xml": DOCM_TYPES,
        "word/document.xml": "<w:document/>",
        "word/vbaProject.bin": "macro",
    }
)
DOCX_WITH_MACRO = _zip(
    {
        "[Content_Types].xml": DOCX_TYPES,
        "word/document.xml": "<w:document/>",
        "word/vbaProject.bin": "macro",
    }
)
PLAIN_ZIP = _zip({"a.txt": "bonjour"})
FAKE_OFFICE = _zip({"[Content_Types].xml": DOCX_TYPES})  # sans word/document.xml
TRUNCATED_ZIP = b"PK\x03\x04" + b"\x00" * 40
