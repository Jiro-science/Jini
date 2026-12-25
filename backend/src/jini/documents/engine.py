"""Remplissage d'un modèle Word (SPEC §6.H, D45, ADR-0048).

Un modèle est un DOCX avec des champs « {{ nom_employe }} ». Jini en lit les champs, en fait un
formulaire, puis les remplit (docxtpl). Un modèle vient d'un utilisateur : avant de l'accepter,
on lit l'arbre de chaque gabarit et l'on n'admet que deux formes, un champ simple et la boucle
des lignes d'une fiche de paie. Ni appel, ni attribut, ni calcul : rien à exécuter. Le rendu passe
en plus par l'environnement restreint de Jinja, qui échappe chaque valeur.
"""

import io
import re
import zipfile
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from docxtpl import DocxTemplate
from jinja2 import StrictUndefined, TemplateSyntaxError, nodes
from jinja2.sandbox import SandboxedEnvironment

MAX_FIELDS = 60
MAX_UNZIPPED = 40 * 1024 * 1024
MAX_VALUE = 2000
NAME = re.compile(r"^[a-z][a-z0-9_]{1,59}$")
# Boucle admise : « {%tr for l in lignes %} » et les champs de chaque ligne.
LOOP, LOOP_FIELDS = "lignes", frozenset({"libelle", "montant"})
# Parties du fichier lues par le moteur ; un gabarit ailleurs est refusé.
_READ = re.compile(r"^word/(document|header\d*|footer\d*)\.xml$")

# Intitulés soignés des champs usuels ; un autre champ prend son nom, sans les « _ ».
LABELS = {
    "nom_employe": "Nom de l'employé(e)",
    "adresse_employe": "Adresse de l'employé(e)",
    "representant": "Représentant de l'entreprise",
    "fonction_representant": "Fonction du représentant",
    "pole": "Pôle",
    "date_debut": "Date de début",
    "date_fin": "Date de fin",
    "date_embauche": "Date d'embauche",
    "date_depart": "Date de départ",
    "date_retour": "Date de retour",
    "date_paiement": "Date du paiement",
    "date_du_jour": "Date du document",
    "type_contrat": "Type et durée du contrat",
    "salaire_base": "Salaire de base",
    "montant_total": "Prix total",
    "montant_recu": "Montant reçu",
    "modalites_paiement": "Modalités de paiement",
    "moyen_paiement": "Moyen de paiement",
    "nom_prestataire": "Nom du prestataire",
    "adresse_prestataire": "Adresse du prestataire",
    "nom_payeur": "Nom du payeur",
    "periode": "Période",
    "societe": "Société",
    "siege": "Siège de la société",
    "rccm": "Numéro RCCM",
    "capital_social": "Capital de la société",
    "nom_cedant": "Cédant",
    "nom_cessionnaire": "Cessionnaire",
    "nombre_actions": "Nombre d'actions",
    "prix_par_action": "Prix par action",
    "prix_total": "Prix total",
    "date_cession": "Date de la cession",
    "decision": "Décision",
    "date_decision": "Date de la décision",
    "forme_decision": "Forme de la décision",
    "participants": "Participants",
    "decision_prise": "Décision prise",
    "motifs": "Motifs",
}


class TemplateRefusedError(ValueError):
    """Modèle refusé : le message dit quoi corriger dans Word."""


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: str  # text, date, amount, long


def _environment() -> SandboxedEnvironment:
    return SandboxedEnvironment(autoescape=True, undefined=StrictUndefined)


def describe(name: str) -> Field:
    """Intitulé et type d'un champ, d'après son nom : « date_debut », « montant_salaire »…"""
    kind = "text"
    if name.startswith("date"):
        kind = "date"
    elif name.startswith(("montant", "salaire")):
        kind = "amount"
    elif name.startswith(("missions", "objet", "motif", "conditions", "texte")):
        kind = "long"
    return Field(name, LABELS.get(name, name.replace("_", " ").capitalize()), kind)


def _check_tree(tree: nodes.Template, names: list[str]) -> bool:
    """Relève les champs dans l'ordre ; refuse toute autre construction. Vrai : boucle de paie."""
    looped = False

    def name_of(node: nodes.Node) -> None:
        if not isinstance(node, nodes.Name) or not NAME.match(node.name):
            raise TemplateRefusedError(
                "Un champ s'écrit {{ nom_du_champ }} : minuscules, chiffres et « _ » seulement."
            )
        if node.name not in names:
            names.append(node.name)

    def outputs(body: list[nodes.Node], item: str | None) -> None:
        nonlocal looped
        for node in body:
            if isinstance(node, nodes.Output):
                for part in node.nodes:
                    if isinstance(part, nodes.TemplateData):
                        continue
                    if (
                        item is not None
                        and isinstance(part, nodes.Getattr)
                        and isinstance(part.node, nodes.Name)
                        and part.node.name == item
                        and part.attr in LOOP_FIELDS
                    ):
                        continue
                    name_of(part)
            elif (
                isinstance(node, nodes.For)
                and item is None
                and isinstance(node.target, nodes.Name)
                and isinstance(node.iter, nodes.Name)
                and node.iter.name == LOOP
                and node.test is None
                and not node.else_
                and not node.recursive
            ):
                looped = True
                outputs(node.body, node.target.name)
            else:
                raise TemplateRefusedError(
                    "Un modèle contient seulement des champs {{ … }}, sans condition ni calcul."
                )

    outputs(tree.body, None)
    return looped


@lru_cache(maxsize=32)
def read_fields(data: bytes) -> tuple[tuple[Field, ...], bool]:
    """Champs d'un modèle, dans l'ordre du document, et s'il porte les lignes d'une fiche. Gardés en
    mémoire : le même fichier donne toujours les mêmes champs."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(e.file_size for e in archive.infolist()) > MAX_UNZIPPED:
                raise TemplateRefusedError("Modèle trop lourd.")
            for entry in archive.namelist():
                if entry.endswith((".xml", ".rels")) and not _READ.match(entry):
                    content = archive.read(entry)
                    if b"{{" in content or b"{%" in content:
                        raise TemplateRefusedError(
                            "Placez les champs dans le texte, l'en-tête ou le pied de page."
                        )
        template = DocxTemplate(io.BytesIO(data))
        template.init_docx()
        sources = [template.get_xml()]
        for uri in (template.HEADER_URI, template.FOOTER_URI):
            sources += [
                template.get_part_xml(part) for _, part in template.get_headers_footers(uri)
            ]
        names: list[str] = []
        looped = False
        for source in sources:
            tree = _environment().parse(template.patch_xml(source))
            looped = _check_tree(tree, names) or looped
    except TemplateRefusedError:
        raise
    except TemplateSyntaxError as exc:
        raise TemplateRefusedError("Un champ est mal fermé : {{ nom_du_champ }}.") from exc
    except Exception as exc:
        raise TemplateRefusedError("Ce fichier Word ne se lit pas comme un modèle.") from exc
    if not names:
        raise TemplateRefusedError("Aucun champ trouvé : écrivez par exemple {{ nom_employe }}.")
    if len(names) > MAX_FIELDS:
        raise TemplateRefusedError(f"{MAX_FIELDS} champs au plus.")
    return tuple(describe(n) for n in names), looped


def fill(data: bytes, values: dict[str, str], lines: list[tuple[str, str]] | None = None) -> bytes:
    """Le DOCX rempli. Chaque champ du modèle doit avoir sa valeur, vide comprise."""
    fields, looped = read_fields(data)
    context: dict[str, Any] = {f.name: values[f.name][:MAX_VALUE] for f in fields}
    if looped:
        context[LOOP] = [{"libelle": label, "montant": amount} for label, amount in lines or []]
    template = DocxTemplate(io.BytesIO(data))
    template.render(context, _environment())
    out = io.BytesIO()
    template.save(out)
    return out.getvalue()
