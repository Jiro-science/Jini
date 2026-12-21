"""Les dix profils fictifs de la démonstration, communs au jeu local et à la démo Render.

Tout est fictif : aucun nom réel de l'entreprise.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Person:
    username: str
    given_name: str
    family_name: str
    role: str  # libellé pour la liste des comptes
    function: str | None = None
    department: str | None = None
    capacity: str | None = None


PEOPLE = (
    Person(
        "president",
        "Arnaud",
        "Mintsa Ella",
        "Président, fondateur",
        "president",
        "Direction",
        "founder",
    ),
    Person(
        "fondatrice",
        "Clarisse",
        "Ondo Mezui",
        "Directrice générale, fondatrice",
        "general_manager",
        "Direction",
        "founder",
    ),
    Person("fondateur", "Serge", "Nzoghe Bibang", "Fondateur (sans fonction)", capacity="founder"),
    Person("finance", "Rachelle", "Moussavou", "Responsable finance", "finance", "Finance"),
    Person("admin", "Kévin", "Boussougou", "Administrateur technique", "tech_admin", "Technique"),
    Person(
        "chef-pole",
        "Prisca",
        "Abogo Nzé",
        "Cheffe du pôle Opérations",
        "department_head",
        "Opérations",
    ),
    Person("rh", "Ghislain", "Mbadinga", "Ressources humaines", "hr", "Direction"),
    Person("salarie", "Yannick", "Koumba", "Salarié, pôle Opérations", "employee", "Opérations"),
    Person("commercial", "Nadège", "Mouele", "Salariée, pôle Commercial", "employee", "Commercial"),
    Person("associe", "Hortense", "Mabika", "Associée extérieure", capacity="external_shareholder"),
)
DEPARTMENTS = ("Direction", "Finance", "Opérations", "Technique", "Commercial")
