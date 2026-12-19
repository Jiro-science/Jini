"""Modèles de départ (porteur, 19/12/2026 : « des modèles provisoires, qui peuvent être changés »).

Ils donnent une base à corriger : des rubriques usuelles, sans clause juridique inventée. Les
points de droit sont laissés à compléter et chaque document porte la mention « PROVISOIRE » tant
que le Président n'a pas validé une version (RG-28). Le DOCX est construit à la demande : aucun
binaire dans le dépôt.
"""

import io
from dataclasses import dataclass
from functools import cache
from typing import Literal

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.table import _Cell

COMPANY = "TaxiPay SAS"
PAYSLIP = "bulletin_paie"


@dataclass(frozen=True)
class Builtin:
    code: str
    name: str
    help: str
    parts: tuple[tuple[str, str], ...]
    # Acte rempli depuis un registre : une cession du capital, ou une décision.
    source: Literal["share_transfer", "decision"] | None = None


_SIGN = (("sign", "Fait à {{ ville }}, le {{ date_du_jour }}."),)

BUILTINS: tuple[Builtin, ...] = (
    Builtin(
        "contrat_travail",
        "Contrat de travail",
        "Pour une embauche",
        (
            ("p", "Entre TaxiPay SAS, représentée par {{ representant }}, d'une part,"),
            ("p", "et {{ nom_employe }}, demeurant à {{ adresse_employe }}, d'autre part."),
            ("h", "1. Engagement"),
            (
                "p",
                "{{ nom_employe }} est engagé(e) comme {{ poste }}, au pôle {{ pole }}, à compter "
                "du {{ date_debut }}.",
            ),
            ("h", "2. Type et durée du contrat"),
            ("p", "{{ type_contrat }}"),
            ("h", "3. Missions"),
            ("p", "{{ missions }}"),
            ("h", "4. Lieu et horaires"),
            ("p", "{{ lieu_et_horaires }}"),
            ("h", "5. Rémunération"),
            ("p", "Salaire de base mensuel : {{ salaire_base }}."),
            ("h", "6. Autres conditions"),
            (
                "p",
                "Période d'essai, congés, confidentialité et fin du contrat : {{ conditions }}",
            ),
            *_SIGN,
            ("two", "Pour TaxiPay|{{ nom_employe }}"),
        ),
    ),
    Builtin(
        "attestation_travail",
        "Attestation de travail",
        "Prouver qu'une personne travaille ici",
        (
            (
                "p",
                "Je soussigné(e) {{ representant }}, {{ fonction_representant }} de TaxiPay SAS, "
                "atteste que {{ nom_employe }} est employé(e) par l'entreprise depuis le "
                "{{ date_embauche }}, en qualité de {{ poste }}.",
            ),
            (
                "p",
                "Cette attestation est délivrée à la demande de l'intéressé(e) pour servir et "
                "valoir ce que de droit.",
            ),
            *_SIGN,
            ("two", "|{{ representant }}"),
        ),
    ),
    Builtin(
        "contrat_prestation",
        "Contrat de prestation",
        "Avec un indépendant ou une entreprise",
        (
            ("p", "Entre TaxiPay SAS, représentée par {{ representant }}, le client,"),
            ("p", "et {{ nom_prestataire }}, {{ adresse_prestataire }}, le prestataire."),
            ("h", "1. Objet"),
            ("p", "{{ objet }}"),
            ("h", "2. Durée"),
            ("p", "Du {{ date_debut }} au {{ date_fin }}."),
            ("h", "3. Prix et paiement"),
            ("p", "Prix : {{ montant_total }}. Paiement : {{ modalites_paiement }}."),
            ("h", "4. Confidentialité"),
            (
                "p",
                "Chaque partie garde confidentielles les informations reçues de l'autre pour "
                "l'exécution du contrat.",
            ),
            ("h", "5. Autres conditions"),
            ("p", "{{ conditions }}"),
            *_SIGN,
            ("two", "Pour TaxiPay|{{ nom_prestataire }}"),
        ),
    ),
    Builtin(
        "ordre_mission",
        "Ordre de mission",
        "Pour un déplacement professionnel",
        (
            (
                "p",
                "{{ nom_employe }}, {{ poste }}, est chargé(e) de se rendre à {{ destination }} du "
                "{{ date_depart }} au {{ date_retour }}.",
            ),
            ("h", "Objet de la mission"),
            ("p", "{{ objet }}"),
            ("h", "Transport et frais"),
            ("p", "{{ transport_et_frais }}"),
            *_SIGN,
            ("two", "|{{ representant }}"),
        ),
    ),
    Builtin(
        "recu_paiement",
        "Reçu de paiement",
        "Quand l'entreprise reçoit de l'argent",
        (
            (
                "p",
                "TaxiPay SAS reconnaît avoir reçu de {{ nom_payeur }} la somme de "
                "{{ montant_recu }}, le {{ date_paiement }}, par {{ moyen_paiement }}.",
            ),
            ("h", "Motif"),
            ("p", "{{ motif }}"),
            *_SIGN,
            ("two", "|{{ representant }}"),
        ),
    ),
    Builtin(
        "acte_cession",
        "Acte de cession d'actions",
        "Se remplit depuis une cession du capital",
        (
            (
                "p",
                "{{ societe }}, société au capital de {{ capital_social }}, siège : {{ siege }}, "
                "RCCM : {{ rccm }}.",
            ),
            ("p", "Entre {{ nom_cedant }}, ci-après « le Cédant »,"),
            ("p", "et {{ nom_cessionnaire }}, ci-après « le Cessionnaire »."),
            ("h", "1. Objet"),
            (
                "p",
                "Le Cédant cède au Cessionnaire, qui accepte, {{ nombre_actions }} actions de "
                "{{ societe }}.",
            ),
            ("h", "2. Prix"),
            (
                "p",
                "La cession est consentie au prix de {{ prix_par_action }} par action, soit un "
                "prix total de {{ prix_total }}.",
            ),
            ("h", "3. Date"),
            (
                "p",
                "La cession prend effet le {{ date_cession }}, sous réserve des statuts et du "
                "pacte d'actionnaires.",
            ),
            ("h", "4. Opposabilité"),
            (
                "p",
                "La cession sera signifiée à la société et inscrite au registre des mouvements "
                "de titres.",
            ),
            ("sign", "Fait le {{ date_du_jour }}."),
            ("two", "{{ nom_cedant }}|{{ nom_cessionnaire }}"),
        ),
        "share_transfer",
    ),
    Builtin(
        "ordre_mouvement",
        "Ordre de mouvement de titres",
        "Se remplit depuis une cession du capital",
        (
            ("p", "Société : {{ societe }}, RCCM : {{ rccm }}."),
            (
                "p",
                "{{ nom_cedant }} donne ordre à la société de transférer {{ nombre_actions }} "
                "actions de son compte au compte de {{ nom_cessionnaire }}, au prix total de "
                "{{ prix_total }}, avec effet au {{ date_cession }}.",
            ),
            ("sign", "Fait le {{ date_du_jour }}."),
            ("two", "|{{ nom_cedant }}"),
        ),
        "share_transfer",
    ),
    Builtin(
        "proces_verbal",
        "Procès-verbal de décision",
        "Se remplit depuis une décision du registre",
        (
            ("p", "{{ societe }}, siège : {{ siege }}, RCCM : {{ rccm }}."),
            ("pairs", "Décision|{{ decision }}"),
            ("pairs", "Date|{{ date_decision }}"),
            ("pairs", "Forme|{{ forme_decision }}"),
            ("pairs", "Participants|{{ participants }}"),
            ("h", "Décision prise"),
            ("p", "{{ decision_prise }}"),
            ("h", "Motifs"),
            ("p", "{{ motifs }}"),
            ("sign", "Établi le {{ date_du_jour }}."),
        ),
        "decision",
    ),
    Builtin(
        PAYSLIP,
        "Fiche de paie",
        "Remplie par le fichier du comptable",
        (
            ("p", "Période : {{ periode }}"),
            ("pairs", "Employé|{{ nom_employe }}|Poste|{{ poste }}"),
            ("pairs", "Pôle|{{ pole }}|Embauche|{{ date_embauche }}"),
            ("lines", ""),
            ("total", "Salaire brut|{{ montant_brut }}"),
            ("total", "Total des retenues|{{ montant_retenues }}"),
            ("total", "Net à payer|{{ montant_net }}"),
            (
                "small",
                "Montants calculés par le comptable de l'entreprise. Jini ne calcule ni cotisation "
                "ni impôt.",
            ),
        ),
    ),
)
BY_CODE = {b.code: b for b in BUILTINS}


def _underline(cell: _Cell) -> None:
    """Un filet gris sous la cellule, et de l'air autour du texte."""
    borders, bottom = OxmlElement("w:tcBorders"), OxmlElement("w:bottom")
    for name, value in (("val", "single"), ("sz", "4"), ("space", "0"), ("color", "D5DDD9")):
        bottom.set(qn(f"w:{name}"), value)
    borders.append(bottom)
    cell._tc.get_or_add_tcPr().append(borders)
    paragraph = cell.paragraphs[0].paragraph_format
    paragraph.space_before = paragraph.space_after = Pt(5)


@cache
def build(code: str) -> bytes:
    """Le DOCX d'un modèle de départ."""
    model = BY_CODE[code]
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2.3)
    section.top_margin = section.bottom_margin = Cm(2)
    style = doc.styles["Normal"]
    style.font.name, style.font.size = "Arial", Pt(11)
    style.paragraph_format.space_after = Pt(8)
    head = doc.add_paragraph().add_run(COMPANY)
    head.bold, head.font.size, head.font.color.rgb = True, Pt(12), RGBColor(5, 130, 78)
    title = doc.add_paragraph()
    title.paragraph_format.space_before, title.paragraph_format.space_after = Pt(18), Pt(18)
    run = title.add_run(model.name)
    run.bold, run.font.size = True, Pt(20)
    table = None
    for kind, text in model.parts:
        if kind not in ("pairs", "total"):
            table = None
        if kind == "h":
            p = doc.add_paragraph()
            p.paragraph_format.space_before, p.paragraph_format.keep_with_next = Pt(10), True
            p.add_run(text).bold = True
        elif kind == "sign":
            doc.add_paragraph(text).paragraph_format.space_before = Pt(24)
        elif kind == "small":
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(20)
            p.add_run(text).font.size = Pt(8.5)
        elif kind == "two":
            cells = doc.add_table(rows=1, cols=2).rows[0].cells
            for cell, label in zip(cells, text.split("|"), strict=True):
                cell.text = label
        elif kind == "lines":
            doc.add_paragraph()
            grid = doc.add_table(rows=4, cols=2)
            for cell, label in zip(grid.rows[0].cells, ("Élément", "Montant"), strict=True):
                cell.text = label
            # Trois lignes : le début de la boucle, la ligne répétée, la fin.
            grid.rows[1].cells[0].text = "{%tr for l in lignes %}"
            grid.rows[2].cells[0].text = "{{ l.libelle }}"
            grid.rows[2].cells[1].text = "{{ l.montant }}"
            grid.rows[3].cells[0].text = "{%tr endfor %}"
            for row in (grid.rows[0], grid.rows[2]):
                row.cells[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
                for cell in row.cells:
                    _underline(cell)
            for cell in grid.rows[0].cells:
                cell.paragraphs[0].runs[0].bold = True
            doc.add_paragraph()
        elif kind in ("pairs", "total"):
            values = text.split("|")
            if table is None or len(table.columns) != len(values):
                table = doc.add_table(rows=0, cols=len(values))
            for index, (cell, value) in enumerate(zip(table.add_row().cells, values, strict=True)):
                paragraph = cell.paragraphs[0]
                paragraph.add_run(value).bold = kind == "total" or index % 2 == 1
                if kind == "total" and index == 1:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        else:
            doc.add_paragraph(text)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
