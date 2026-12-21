"""Partenaires (SPEC §6.I, #167) : qui voit, qui crée, qui fait avancer une fiche.

- **Voir** : les fondateurs et la direction (Président, directeur général, finance, responsables
  de pôle) voient tout ; un membre d'un pôle voit les partenaires de son pôle ; le référent voit
  toujours sa fiche.
- **Créer** : la direction (porteur, 20/12/2026). Le référent est une personne qui verra la
  fiche (direction, fondateur ou membre d'un pôle concerné).
- **Statut** : le référent seul, avec un pourquoi. `signed` ne vient que de la signature (§6.H) :
  personne ne le choisit à la main.
- **Commenter** : toute personne qui voit la fiche.
Interface pure ; tests/test_policies_partners.py en est la spécification.
"""

import uuid
from dataclasses import dataclass, field

from jini.policies.common import PolicyDecision, allow, block

STATUSES = ("targeted", "in_discussion", "to_sign", "signed", "ended")
# Statuts possibles à la création.
INITIAL = ("targeted", "in_discussion")
DIRECTION = frozenset({"president", "general_manager", "finance", "department_head"})
# Changements permis à la main. `ended` → `in_discussion` : choix prudent en attente du
# porteur (VERSION-1.md §3), avec un pourquoi comme tout changement.
MOVES: dict[str, frozenset[str]] = {
    "targeted": frozenset({"in_discussion", "ended"}),
    "in_discussion": frozenset({"to_sign", "ended"}),
    "to_sign": frozenset({"in_discussion", "ended"}),
    "signed": frozenset({"ended"}),
    "ended": frozenset({"in_discussion"}),
}
# Une demande de signature se rattache à une fiche en discussion ou prête à signer.
SIGNABLE = frozenset({"in_discussion", "to_sign"})


@dataclass(frozen=True)
class Member:
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    roles: frozenset[str] = frozenset()
    departments: frozenset[uuid.UUID] = frozenset()

    @property
    def sees_all(self) -> bool:
        return bool(self.roles & (DIRECTION | {"founder"}))


@dataclass(frozen=True)
class Partner:
    referent: uuid.UUID | None
    departments: frozenset[uuid.UUID] = frozenset()
    status: str = "targeted"


def may_see(member: Member, partner: Partner) -> bool:
    return (
        member.sees_all
        or member.id == partner.referent
        or bool(member.departments & partner.departments)
    )


def may_create(
    member: Member, referent: Member, departments: frozenset[uuid.UUID]
) -> PolicyDecision:
    if not member.roles & DIRECTION:
        return block("La direction crée les fiches des partenaires")
    if not may_see(referent, Partner(referent=None, departments=departments)):
        return block(
            "Le référent doit pouvoir voir la fiche : direction ou membre d'un pôle concerné"
        )
    return allow()


def may_move(member: Member, partner: Partner, status: str) -> PolicyDecision:
    if not may_see(member, partner):
        return block("Partenaire introuvable")
    if member.id != partner.referent:
        return block("Seul le référent change le statut ; les autres commentent")
    if status == "signed":
        return block("Un partenariat est signé par la signature électronique, pas à la main")
    if status not in MOVES.get(partner.status, frozenset()):
        return block("Ce changement de statut n'est pas possible")
    return allow()


def may_send_for_signature(member: Member, partner: Partner) -> PolicyDecision:
    if not may_see(member, partner):
        return block("Partenaire introuvable")
    if member.id != partner.referent:
        return block("Le référent envoie le partenariat à la signature")
    if partner.status not in SIGNABLE:
        return block("Seul un partenariat en discussion ou prêt à signer part à la signature")
    return allow()


def next_statuses(member: Member, partner: Partner) -> list[str]:
    """Les statuts que la personne peut choisir maintenant (le menu de la fiche)."""
    return [s for s in STATUSES if may_move(member, partner, s).allowed]
