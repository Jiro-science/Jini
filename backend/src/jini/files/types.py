"""Type réel d'un fichier, d'après son contenu (magic bytes), jamais d'après son nom.

Liste blanche (SPEC §4.7) : PDF, JPG, PNG, HEIC, DOCX, XLSX. Tout le reste est refusé, y compris
les documents Office à macros. Pour DOCX et XLSX (archives ZIP), seul l'index de l'archive est lu,
puis le petit fichier des types de contenu après contrôle de sa taille : rien d'autre n'est
décompressé (pas de bombe ZIP possible ici).
"""

import io
import zipfile
from enum import StrEnum

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}
CONTENT_TYPES = "[Content_Types].xml"
MAX_CONTENT_TYPES_BYTES = 256 * 1024
MAX_ZIP_ENTRIES = 10_000


class FileKind(StrEnum):
    PDF = "pdf"
    JPEG = "jpeg"
    PNG = "png"
    HEIC = "heic"
    DOCX = "docx"
    XLSX = "xlsx"


MEDIA_TYPES: dict[FileKind, str] = {
    FileKind.PDF: "application/pdf",
    FileKind.JPEG: "image/jpeg",
    FileKind.PNG: "image/png",
    FileKind.HEIC: "image/heic",
    FileKind.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    FileKind.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

# Extensions admises pour chaque type : un nom qui annonce autre chose que le contenu est refusé.
EXTENSIONS: dict[str, FileKind] = {
    "pdf": FileKind.PDF,
    "jpg": FileKind.JPEG,
    "jpeg": FileKind.JPEG,
    "png": FileKind.PNG,
    "heic": FileKind.HEIC,
    "heif": FileKind.HEIC,
    "docx": FileKind.DOCX,
    "xlsx": FileKind.XLSX,
}

# Aperçu direct dans le navigateur (SPEC §4.7) ; les autres sont toujours téléchargés.
PREVIEWABLE = {FileKind.PDF, FileKind.JPEG, FileKind.PNG}


def detect(data: bytes) -> FileKind | None:
    if data.startswith(b"%PDF-"):
        return FileKind.PDF
    if data.startswith(b"\xff\xd8\xff"):
        return FileKind.JPEG
    if data.startswith(PNG_SIGNATURE):
        return FileKind.PNG
    if data[4:8] == b"ftyp" and data[8:12] in HEIC_BRANDS:
        return FileKind.HEIC
    if data.startswith(b"PK\x03\x04"):
        return _office(data)
    return None


def _office(data: bytes) -> FileKind | None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ZIP_ENTRIES:
                return None
            names = {entry.filename.lower() for entry in entries}
            # Macros : jamais, quel que soit le nom du fichier.
            if any(name.endswith("vbaproject.bin") for name in names):
                return None
            info = next((e for e in entries if e.filename == CONTENT_TYPES), None)
            if info is None or info.file_size > MAX_CONTENT_TYPES_BYTES or info.flag_bits & 0x1:
                return None
            content_types = archive.read(info).decode("utf-8", errors="replace")
    except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, RuntimeError, OSError):
        return None
    if "macroEnabled" in content_types:
        return None
    if "wordprocessingml.document.main+xml" in content_types and "word/document.xml" in names:
        return FileKind.DOCX
    if "spreadsheetml.sheet.main+xml" in content_types and "xl/workbook.xml" in names:
        return FileKind.XLSX
    return None
