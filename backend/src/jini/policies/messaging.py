"""Messagerie (SPEC §6.L, ADR-0053, RG-39 à RG-42) : qui écrit à qui, qui crée, ajoute, lit,
épingle et traite un signalement.

- **Interne** : toute personne qui a une fonction en cours ou la qualité de fondateur, même si
  elle est aussi associée extérieure (RG-42 : les droits s'additionnent).
- **Associée extérieure seulement** : elle n'échange en privé qu'avec la direction et les
  fondateurs, et parle dans les groupes où on l'ajoute. Ni équipe, ni canal.
- Aucun rôle n'ouvre une conversation dont on n'est pas participant (RG-39).
Interface pure ; tests/test_policies_messaging.py en est la spécification.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from jini.policies.common import PolicyDecision, allow, block
from jini.policies.partners import DIRECTION

FOUNDER = "founder"
SHAREHOLDER = "external_shareholder"
PRESIDENT = "president"
HEAD = "department_head"

# Contenu d'un message supprimé, et version remplacée par une correction : effacés après ce délai.
ERASED_AFTER = timedelta(days=30)
# Après son départ d'un groupe : relire et signaler ce qu'on y a vécu, rien d'autre (ADR-0053).
FORMER_ACCESS = timedelta(days=30)
# Motif et suite d'un signalement clos (durée à faire vérifier par un juriste, SPEC §15).
REPORT_KEPT_MONTHS = 12
# Appareil qui ne reçoit plus de notification.
DEVICE_KEPT = timedelta(days=30)
# Envoi prévu : une heure de retard (serveur arrêté), et c'est l'auteur qui décide.
LATE_AFTER = timedelta(hours=1)
# Envoi prévu ou rappel : au plus dans un an.
LONGEST_WAIT = timedelta(days=366)
# Messages transmis avec un message signalé, de chaque côté.
REPORT_NEIGHBOURS = 5
# Prénoms montrés pour un groupe sans nom.
NAMES_SHOWN = 3
# Réactions possibles (codes stockés ; l'interface affiche le dessin).
REACTIONS = ("like", "heart", "laugh", "surprise", "sad", "thanks", "done", "seen")


@dataclass(frozen=True)
class Person:
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    roles: frozenset[str] = frozenset()
    # Pôles où la personne exerce une fonction, et ceux dont elle est responsable.
    departments: frozenset[uuid.UUID] = frozenset()
    heads: frozenset[uuid.UUID] = frozenset()

    @property
    def internal(self) -> bool:
        return bool(self.roles - {SHAREHOLDER})

    @property
    def member(self) -> bool:
        """A au moins un rôle en cours : sans rôle, pas de messagerie."""
        return bool(self.roles)

    @property
    def leads(self) -> bool:
        """Direction ou fondateur : ceux à qui un associé extérieur peut écrire."""
        return bool(self.roles & (DIRECTION | {FOUNDER}))


@dataclass(frozen=True)
class Team:
    """`company` : toute l'entreprise ; `department` : un pôle ; `shared` : créée par la
    direction, avec une liste de membres."""

    kind: str
    department: uuid.UUID | None = None
    active: bool = True
    members: frozenset[uuid.UUID] = frozenset()


@dataclass(frozen=True)
class Conversation:
    kind: str  # direct, group, channel
    # Participants présents (privé et groupe) ; vide pour un canal, ouvert à son équipe.
    participants: frozenset[uuid.UUID] = frozenset()
    team: Team | None = None


def in_team(person: Person, team: Team) -> bool:
    if not person.internal:
        return False
    if team.kind == "company":
        return True
    if team.kind == "department":
        return team.department is not None and team.department in person.departments
    return person.id in team.members


def may_read(person: Person, conversation: Conversation) -> bool:
    if not person.member:
        return False
    if conversation.kind == "channel":
        return conversation.team is not None and in_team(person, conversation.team)
    return person.id in conversation.participants


def may_contact(person: Person, other: Person) -> bool:
    """Échanger en privé. La règle vaut dans les deux sens : sinon l'un ne pourrait répondre."""
    if person.id == other.id or not person.member or not other.member:
        return False
    if person.internal and other.internal:
        return True
    inside = person if person.internal else other
    return inside.internal and inside.leads


def may_write(
    person: Person, conversation: Conversation, other: Person | None = None
) -> PolicyDecision:
    """`other` : l'autre personne d'une conversation privée."""
    if not may_read(person, conversation):
        return block("Conversation introuvable")
    if conversation.kind == "direct" and (other is None or not may_contact(person, other)):
        return block("Vous ne pouvez plus écrire à cette personne")
    if conversation.team is not None and not conversation.team.active:
        return block("Ce pôle est fermé : le canal se lit seulement")
    return allow()


def too_late(send_at: datetime, at: datetime) -> bool:
    """Un message prévu ne part pas avec plus d'une heure de retard."""
    return at - send_at > LATE_AFTER


def may_forward(source: Conversation, *, same: bool) -> PolicyDecision:
    """`source` : conversation que la personne lit ; `same` : vers cette même conversation. Écrire
    dans la conversation d'arrivée se vérifie à part (`may_write`)."""
    if source.kind != "channel" and not same:
        return block("Un message privé ou de groupe ne sort pas de sa conversation")
    return allow()


def may_open_thread(conversation: Conversation) -> PolicyDecision:
    """Un fil range les réponses d'un canal ; ailleurs, on répond dans la conversation."""
    if conversation.kind != "channel":
        return block("Les fils n'existent que dans les canaux")
    return allow()


def may_close_poll(person: Person, *, author: uuid.UUID) -> PolicyDecision:
    if person.id != author:
        return block("L'auteur du sondage le clôt")
    return allow()


def may_create_group(person: Person) -> PolicyDecision:
    if not person.internal:
        return block("Un associé extérieur ne crée pas de groupe")
    return allow()


def group_label(names: Sequence[str]) -> str:
    """Nom affiché d'un groupe sans nom : les prénoms des autres participants."""
    if not names:
        return "Groupe"
    shown = ", ".join(names[:NAMES_SHOWN])
    more = len(names) - NAMES_SHOWN
    if more <= 0:
        return shown
    return f"{shown} et {more} {'autre' if more == 1 else 'autres'}"


def may_extend(person: Person, conversation: Conversation) -> PolicyDecision:
    """Ajouter des personnes à une conversation à deux : un nouveau groupe naît, avec ou sans
    l'historique ; la conversation à deux ne change pas."""
    if not may_read(person, conversation):
        return block("Conversation introuvable")
    if conversation.kind != "direct":
        return block("Seule une conversation à deux donne un nouveau groupe")
    return may_create_group(person)


def may_read_shared(person: Person, conversation: Conversation, *, hidden_until: int) -> bool:
    """L'historique partagé précède tout message du groupe : qui n'a pas tout l'historique du
    groupe n'a pas non plus celui-là. Quitter le groupe le ferme."""
    return conversation.kind == "group" and hidden_until == 0 and may_read(person, conversation)


def may_change_participants(person: Person, conversation: Conversation) -> PolicyDecision:
    """Ajouter, retirer quelqu'un d'autre, renommer un groupe (usage de Teams)."""
    if not may_read(person, conversation):
        return block("Conversation introuvable")
    if conversation.kind != "group":
        return block("Seul un groupe change de participants")
    if not person.internal:
        return block("Un associé extérieur ne change pas un groupe")
    return allow()


def may_join_group(person: Person) -> PolicyDecision:
    if not person.member:
        return block("Cette personne n'a pas accès à la messagerie")
    return allow()


def may_create_team(person: Person) -> PolicyDecision:
    if not person.roles & DIRECTION:
        return block("La direction crée les équipes communes")
    return allow()


def may_change_team(person: Person, team: Team) -> PolicyDecision:
    """Membres d'une équipe commune."""
    if team.kind != "shared" or not in_team(person, team):
        return block("Équipe introuvable")
    if not person.roles & DIRECTION:
        return block("La direction gère les membres d'une équipe commune")
    return allow()


def may_create_channel(person: Person, team: Team) -> PolicyDecision:
    if not in_team(person, team) or not team.active:
        return block("Équipe introuvable")
    if team.kind == "department" and team.department in person.heads:
        return allow()
    if team.kind == "shared" and person.roles & DIRECTION:
        return allow()
    return block("Le responsable du pôle ajoute les canaux de son équipe")


def may_pin(person: Person, conversation: Conversation) -> PolicyDecision:
    if not may_read(person, conversation):
        return block("Conversation introuvable")
    team = conversation.team
    if team is None:
        return allow()
    if person.roles & (DIRECTION - {HEAD}):
        return allow()
    if HEAD in person.roles and (team.kind != "department" or team.department in person.heads):
        return allow()
    return block("Dans un canal, le responsable du pôle et la direction épinglent un message")


def report_handlers(
    people: Iterable[Person], *, author: uuid.UUID, reporter: uuid.UUID
) -> frozenset[uuid.UUID]:
    """Qui reçoit un signalement (RG-41) : le Président ; un fondateur si le Président est
    l'auteur du message ou celui qui signale, ou s'il n'y a pas de Président. Personne ne traite
    un signalement qui le concerne. Vide : personne ne peut le traiter, il reste bloqué."""
    concerned = {author, reporter}
    known = [p for p in people if p.id not in concerned]
    presidents = frozenset(p.id for p in known if PRESIDENT in p.roles)
    return presidents or frozenset(p.id for p in known if FOUNDER in p.roles)
