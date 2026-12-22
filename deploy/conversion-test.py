"""Conversion en PDF face à des documents piégés (#180, faille F5), sur la pile lancée.

Un document Word peut pointer vers une image ou un texte extérieur : un fichier du conteneur, ou
une adresse du réseau interne. La conversion ne doit ni lire l'un ni appeler l'autre. Un témoin
(la même image, embarquée) prouve que le contrôle voit bien une image quand il y en a une.

Usage (racine du dépôt) :
  docker compose --env-file .env.example exec -T api python - < deploy/conversion-test.py
"""

import io
import struct
import sys
import threading
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer

from pyhanko.pdf_utils.reader import PdfFileReader

from jini.config import Settings
from jini.files.types import FileKind
from jini.signatures.convert import convert

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
D = "http://schemas.openxmlformats.org/drawingml/2006"
P = "http://schemas.openxmlformats.org/package/2006"
PORT = 8099
# Présente dans l'image de Gotenberg : une image locale qu'un lien pourrait viser.
LOCAL_IMAGE = "file:///usr/share/pixmaps/debian-logo.png"

calls: list[str] = []


class Listener(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.end_headers()
        self.wfile.write(png())

    def log_request(self, *args: object) -> None:
        # Appelé pour toute requête, même d'une méthode non prévue.
        calls.append(self.requestline)

    def log_message(self, *args: object) -> None:
        pass


def png() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + crc

    header = struct.pack(">IIBBBBB", 40, 40, 8, 2, 0, 0, 0)
    rows = (b"\0" + b"\xff\0\0" * 40) * 40
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def docx(*, image: str = "", embedded: bool = False, text: str = "") -> bytes:
    """Document Word avec une image (liée ou embarquée) ou un champ INCLUDETEXT."""
    body, relation = "<w:p><w:r><w:t>Contrat</w:t></w:r></w:p>", ""
    if embedded:
        image = "media/i.png"
    if image:
        mode = "" if embedded else ' TargetMode="External"'
        relation = f'<Relationship Id="rId9" Type="{R}/image" Target="{image}"{mode}/>'
        source = "embed" if embedded else "link"
        size = 'cx="1800000" cy="1800000"'
        body += (
            f'<w:p><w:r><w:drawing><wp:inline xmlns:wp="{D}/wordprocessingDrawing">'
            f'<wp:extent {size}/><wp:docPr id="1" name="i"/><a:graphic xmlns:a="{D}/main">'
            f'<a:graphicData uri="{D}/picture"><pic:pic xmlns:pic="{D}/picture"><pic:nvPicPr>'
            '<pic:cNvPr id="1" name="i"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill>'
            f'<a:blip r:{source}="rId9"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext {size}/></a:xfrm>'
            '<a:prstGeom prst="rect"/></pic:spPr></pic:pic></a:graphicData></a:graphic>'
            "</wp:inline></w:drawing></w:r></w:p>"
        )
    if text:
        body += (
            '<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r>'
            f'<w:instrText xml:space="preserve"> INCLUDETEXT "{text}" </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>vide</w:t></w:r>'
            '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>'
        )
    word = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
    parts: dict[str, str | bytes] = {
        "[Content_Types].xml": f'<Types xmlns="{P}/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/word/document.xml" ContentType="{word}"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{P}/relationships"><Relationship Id="rId1" '
        f'Type="{R}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": f'<Relationships xmlns="{P}/relationships">'
        f"{relation}</Relationships>",
        "word/document.xml": f'<w:document xmlns:w="{W}" xmlns:r="{R}"><w:body>{body}'
        "</w:body></w:document>",
    }
    if embedded:
        parts["word/media/i.png"] = png()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return out.getvalue()


def images(pdf: bytes) -> int:
    resources = PdfFileReader(io.BytesIO(pdf)).root["/Pages"]["/Kids"][0]["/Resources"]
    if "/XObject" not in resources:
        return 0
    objects = resources["/XObject"]
    return sum(1 for name in objects if objects[name]["/Subtype"] == "/Image")


def drawing(pdf: bytes) -> bytes:
    """Ce qui est dessiné sur la première page."""
    content = PdfFileReader(io.BytesIO(pdf)).root["/Pages"]["/Kids"][0]["/Contents"]
    return bytes(content.data)


def main() -> int:
    settings = Settings()
    threading.Thread(target=HTTPServer(("", PORT), Listener).serve_forever, daemon=True).start()

    def pdf(**document: str | bool) -> bytes:
        return convert(settings, docx(**document), FileKind.DOCX)  # type: ignore[arg-type]

    address = f"http://api:{PORT}"
    checks = {
        "témoin : une image embarquée est bien vue": images(pdf(embedded=True)) == 1,
        "image liée à un fichier local absente": images(pdf(image=LOCAL_IMAGE)) == 0,
        "image liée à /etc/hostname absente": images(pdf(image="file:///etc/hostname")) == 0,
        "texte de /etc/hostname absent": drawing(pdf(text="file:///etc/hostname"))
        == drawing(pdf(text="file:///absent")),
        "image liée à une adresse absente": images(pdf(image=f"{address}/image.png")) == 0,
    }
    pdf(text=f"{address}/texte.txt")
    checks["aucun appel au réseau interne"] = not calls
    for label, passed in checks.items():
        print(f"{'ok   ' if passed else 'ÉCHEC'} {label}")
    return 0 if all(checks.values()) else 1


sys.exit(main())
