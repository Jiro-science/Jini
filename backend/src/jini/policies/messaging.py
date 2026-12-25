"""Messagerie (SPEC §6.L, ADR-0053, ADR-0054, RG-39 à RG-43) : qui écrit à qui, qui crée, ajoute,
lit, gère, ferme, épingle et traite un signalement.

- **Interne** : toute personne qui a une fonction en cours ou la qualité de fondateur, même si
  elle est aussi associée extérieure (RG-42 : les droits s'additionnent).
- **Associée extérieure seulement** : elle n'échange en privé qu'avec la direction et les
  fondateurs, et parle dans les groupes et les équipes communes où on l'invite. Elle ne crée rien
  et n'est jamais propriétaire.
- Aucun rôle n'ouvre une conversation dont on n'est pas participant (RG-39), ni un canal privé : le
  propriétaire de l'équipe peut le fermer, sans le lire (RG-43).
- **Équipe automatique** (ADR-0056, RG-44) : on y est tant que sa règle correspond, jugée à chaque
  lecture. Seule la direction en exclut quelqu'un.
Interface pure ; tests/test_policies_messaging.py en est la spécification.
"""

import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from jini.policies.common import PolicyDecision, allow, block
from jini.policies.partners import DIRECTION

FOUNDER = "founder"
SHAREHOLDER = "external_shareholder"
PRESIDENT = "president"
HEAD = "department_head"
TECH_ADMIN = "tech_admin"

# Contenu d'un message supprimé, et version remplacée par une correction : effacés après ce délai.
ERASED_AFTER = timedelta(days=30)
# Après son départ d'un groupe : relire et signaler ce qu'on y a vécu, rien d'autre (ADR-0053).
FORMER_ACCESS = timedelta(days=30)
# Motif et suite d'un signalement clos (durée à faire vérifier par un juriste, SPEC §15).
REPORT_KEPT_MONTHS = 12
# Fil d'activité : au-delà, rien n'y apparaît (porteur, 22/12/2026).
ACTIVITY_KEPT = timedelta(days=30)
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


# Créations par personne sur 30 jours, fermées comprises ; leur nombre est un réglage technique.
CREATION_WINDOW = timedelta(days=30)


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
    """`company` : toute l'entreprise ; `department` : un pôle ; `shared` : équipe commune, avec
    une liste de membres et des propriétaires."""

    kind: str
    department: uuid.UUID | None = None
    active: bool = True
    members: frozenset[uuid.UUID] = frozenset()
    # Équipe commune seulement ; ailleurs, les propriétaires se déduisent des fonctions.
    owners: frozenset[uuid.UUID] = frozenset()
    closed: bool = False
    # Réglages des propriétaires : créer un canal, prévenir tout le monde.
    members_create: bool = True
    members_call: bool = True
    # Équipe commune automatique (`RULES`) ; None : manuelle. `departments` : ceux de la règle.
    rule: str | None = None
    departments: frozenset[uuid.UUID] = frozenset()
    # Entrés par la règle et inscrits comme tels : une trace, jamais un droit.
    recorded: frozenset[uuid.UUID] = frozenset()
    # Exclus par la direction, quel que soit le genre d'équipe.
    excluded: frozenset[uuid.UUID] = frozenset()

    @property
    def automatic(self) -> bool:
        return self.kind != "shared" or self.rule is not None


@dataclass(frozen=True)
class Conversation:
    # `private` : canal privé. Un genre à part, pour qu'une règle qui l'oublierait se ferme.
    kind: str  # direct, group, channel, private
    # Participants présents ; vide pour un canal ouvert, lu par son équipe.
    participants: frozenset[uuid.UUID] = frozenset()
    team: Team | None = None
    owners: frozenset[uuid.UUID] = frozenset()
    general: bool = False
    closed: bool = False

    @property
    def is_channel(self) -> bool:
        return self.kind in CHANNELS


CHANNELS = ("channel", "private")

# Règles d'une équipe automatique : tout le monde, les employés, les associés, un ou des pôles.
RULES = ("everyone", "employees", "shareholders", "departments")
# Direction au sens de toute l'entreprise : un responsable de pôle n'a de droit que sur le sien.
COMPANY_DIRECTION = DIRECTION - {HEAD}


def follows_rule(person: Person, team: Team) -> bool:
    """Correspond à la règle de l'équipe, exclusion mise à part. Une personne seulement associée
    extérieure n'entre jamais par « employés » ni par un pôle."""
    rule = {"company": "employees", "department": "departments"}.get(team.kind, team.rule)
    wanted = team.departments | ({team.department} if team.department else set())
    return rule is not None and covers(rule, person, wanted)


def covers(rule: str, person: Person, wanted: Collection[uuid.UUID] = ()) -> bool:
    """La règle seule, sans équipe : sert aussi à dire, à la création, qui y est déjà."""
    if rule == "everyone":
        return person.member
    if rule == "employees":
        return person.internal
    if rule == "shareholders":
        return bool(person.roles & {FOUNDER, SHAREHOLDER})
    if rule == "departments":
        return person.internal and not person.departments.isdisjoint(wanted)
    return False


def in_team(person: Person, team: Team) -> bool:
    return person.member and keeps_place(person, team)


def keeps_place(person: Person, team: Team) -> bool:
    """Encore de l'équipe, même sans pouvoir agir pour l'instant (compte bloqué, droit retiré) ?
    `person` porte ici ses rôles en cours, sans regarder s'ils ouvrent la messagerie."""
    if person.id in team.excluded:
        return False
    return person.id in team.members or follows_rule(person, team)


def may_open_shared(person: Person, pair: Collection[uuid.UUID]) -> PolicyDecision:
    """L'historique d'une conversation à deux ne s'ouvre à quelqu'un que par l'une des deux
    personnes (RG-39) : qui l'a reçu ne le donne pas plus loin."""
    if person.id in pair:
        return allow()
    return block(
        "Seules les deux personnes de la conversation d'origine partagent son historique. "
        "Ajoutez la personne sans l'historique"
    )


def may_create_more(recent: int, limit: int) -> PolicyDecision:
    """Une équipe ou un canal ne se supprime jamais : leur nombre se borne à la création."""
    if recent < limit:
        return allow()
    return block(f"Vous en avez déjà créé {limit} en 30 jours : réessayez plus tard")


def owns_team(person: Person, team: Team) -> bool:
    """Un propriétaire est d'abord membre : ce rôle n'ouvre pas une équipe où l'on n'est pas."""
    if not person.internal or not in_team(person, team):
        return False
    if team.kind == "shared":
        return person.id in team.owners
    if team.kind == "company":
        return bool(person.roles & DIRECTION)
    return team.department in person.heads or bool(person.roles & (DIRECTION - {HEAD}))


def same_channel_name(one: str, other: str) -> bool:
    """Sans égard aux majuscules ni aux espaces : « Projets » et « projets  » se confondent."""
    return " ".join(one.split()).casefold() == " ".join(other.split()).casefold()


def may_name_channel(
    person: Person, name: str, taken: Iterable[tuple[str, Conversation]]
) -> PolicyDecision:
    """Un nom par équipe, comme Teams, canaux fermés compris (RG-50). Un canal privé que la
    personne ne connaît pas ne compte pas : le refus lui apprendrait qu'il existe (RG-43)."""
    for other, conversation in taken:
        known = may_read(person, conversation) or (
            conversation.team is not None and owns_team(person, conversation.team)
        )
        if known and same_channel_name(name, other):
            return block("Un canal de cette équipe porte déjà ce nom")
    return allow()


def may_read(person: Person, conversation: Conversation) -> bool:
    if not person.member:
        return False
    if conversation.is_channel and (
        conversation.team is None or not in_team(person, conversation.team)
    ):
        return False
    return conversation.kind == "channel" or person.id in conversation.participants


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
        return block("Ce pôle est fermé : le canal se lit seulement")
    if conversation.team is not None and conversation.team.closed:
        return block("Cette équipe est fermée : elle se lit seulement")
    if conversation.closed:
        return block("Ce canal est fermé : il se lit seulement")
    return allow()


def may_delete(conversation: Conversation) -> PolicyDecision:
    """Fermé, un canal reste tel qu'il est : rien ne s'y modifie ni ne s'y supprime (RG-59).
    Ailleurs, chacun supprime son message, même à qui il ne peut plus écrire."""
    if conversation.team is not None and not conversation.team.active:
        return block("Ce pôle est fermé : ses messages ne se suppriment plus")
    if conversation.team is not None and conversation.team.closed:
        return block("Cette équipe est fermée : ses messages ne se suppriment plus")
    if conversation.closed:
        return block("Ce canal est fermé : ses messages ne se suppriment plus")
    return allow()


def too_late(send_at: datetime, at: datetime) -> bool:
    """Un message prévu ne part pas avec plus d'une heure de retard."""
    return at - send_at > LATE_AFTER


def may_forward(source: Conversation, *, same: bool) -> PolicyDecision:
    """`source` : conversation que la personne lit ; `same` : vers cette même conversation. Écrire
    dans la conversation d'arrivée se vérifie à part (`may_write`)."""
    if source.kind != "channel" and not same:
        return block("Un message privé, de groupe ou de canal privé ne sort pas de sa conversation")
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
    """Ajouter, retirer quelqu'un d'autre ; renommer un groupe (usage de Teams). Dans un canal
    privé, ses propriétaires seulement."""
    if not may_read(person, conversation):
        return block("Conversation introuvable")
    if conversation.kind == "private":
        if not owns_channel(person, conversation):
            return block("Les propriétaires du canal privé choisissent ses membres")
        return allow()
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
    if not person.internal:
        return block("Un associé extérieur ne crée pas d'équipe")
    return allow()


def may_manage_team(person: Person, team: Team) -> PolicyDecision:
    """Nom, logo, membres, propriétaires, réglages et fermeture d'une équipe commune. Les autres
    équipes suivent les pôles et les fonctions : personne ne les change à la main."""
    if not in_team(person, team):
        return block("Équipe introuvable")
    if team.kind != "shared":
        return block("Jini gère cette équipe d'après les fonctions")
    if not owns_team(person, team):
        return block("Les propriétaires gèrent l'équipe")
    return allow()


def may_administer_team(person: Person, team: Team) -> PolicyDecision:
    """L'administrateur technique tient les équipes communes manuelles, membre ou non, sans en lire
    un message (ADR-0062). Une équipe automatique garde sa règle et sa direction (ADR-0056)."""
    if TECH_ADMIN not in person.roles:
        return block("L'administrateur technique tient les équipes")
    if team.automatic:
        return block("Jini ou la direction gère cette équipe")
    return allow()


def may_administer_member(person: Person, target: uuid.UUID) -> PolicyDecision:
    """Sinon, il s'ouvrirait lui-même les conversations de l'équipe."""
    if person.id == target:
        return block("Un propriétaire de l'équipe doit vous ajouter")
    return allow()


def may_join_team(person: Person, team: Team | None = None) -> PolicyDecision:
    if not person.member:
        return block("Cette personne n'a pas accès à la messagerie")
    if team is not None and person.id in team.excluded:
        return block("La direction a exclu cette personne : elle seule peut la réintégrer")
    return allow()


def may_set_rule(person: Person, rule: str, departments: Collection[uuid.UUID]) -> PolicyDecision:
    """Rendre une équipe automatique. Toute l'entreprise : la direction. Un pôle : son responsable
    aussi, et pour ce pôle seulement."""
    if rule not in RULES or (rule == "departments") != bool(departments):
        return block("Choisissez qui fait partie de l'équipe")
    if person.roles & COMPANY_DIRECTION:
        return allow()
    if rule == "departments" and set(departments) <= person.heads:
        return allow()
    if rule == "departments":
        return block("Un responsable choisit seulement son propre pôle")
    return block("La direction choisit cette règle")


def may_change_rule(
    person: Person, team: Team, rule: str | None, departments: Collection[uuid.UUID] = ()
) -> PolicyDecision:
    """Un propriétaire change le mode ou la règle, s'il a droit à l'ancienne comme à la nouvelle."""
    managed = may_manage_team(person, team)
    if not managed.allowed:
        return managed
    if team.rule is not None:
        current = may_set_rule(person, team.rule, team.departments)
        if not current.allowed:
            return current
    return allow() if rule is None else may_set_rule(person, rule, departments)


def may_be_removed(person: Person, team: Team) -> PolicyDecision:
    """Partir, ou être retiré par un propriétaire. `person` : ses rôles en cours."""
    if person.id not in team.excluded and follows_rule(person, team):
        return block("La règle de l'équipe y place cette personne : elle en sort avec la règle")
    return allow()


def may_exclude(person: Person, team: Team) -> PolicyDecision:
    """Exclure d'une équipe automatique, voir les exclus et les réintégrer : la direction, membre de
    l'équipe comme pour tout le reste (RG-39)."""
    if not in_team(person, team):
        return block("Équipe introuvable")
    if not person.roles & COMPANY_DIRECTION:
        return block("Seule la direction exclut quelqu'un d'une équipe automatique")
    return allow()


def may_be_excluded(person: Person, by: Person, team: Team) -> PolicyDecision:
    if person.id == by.id:
        return block("On ne s'exclut pas soi-même")
    if PRESIDENT in person.roles:
        return block("Personne n'exclut le Président d'une équipe automatique")
    if not team.automatic or not follows_rule(person, team):
        return block("La règle ne place pas cette personne ici : un propriétaire la retire")
    return allow()


def may_be_owner(person: Person) -> PolicyDecision:
    """D'une équipe commune ou d'un canal privé, parmi leurs membres."""
    if not person.internal:
        return block("Un associé extérieur n'est pas propriétaire")
    return allow()


def may_step_down(person: uuid.UUID, owners: frozenset[uuid.UUID]) -> PolicyDecision:
    """Quitter l'équipe, en être retiré ou n'en être plus propriétaire. `owners` : ceux qui ont
    encore accès à la messagerie."""
    if owners == {person}:
        return block("Nommez d'abord un autre propriétaire")
    return allow()


def next_owners(people: Iterable[Person]) -> frozenset[uuid.UUID]:
    """Équipe commune sans propriétaire : le Président le devient."""
    return frozenset(p.id for p in people if PRESIDENT in p.roles)


def may_create_channel(person: Person, team: Team, *, private: bool = False) -> PolicyDecision:
    if not in_team(person, team) or not team.active:
        return block("Équipe introuvable")
    if team.closed:
        return block("Cette équipe est fermée")
    if team.kind == "company":
        return block("Toute l'entreprise n'a que son canal général")
    if not person.internal:
        return block("Un associé extérieur ne crée pas de canal")
    if owns_team(person, team) or (team.kind == "shared" and team.members_create):
        return allow()
    what = "un canal privé" if private else "un canal"
    return block(f"Les propriétaires de l'équipe y créent {what}")


def owns_channel(person: Person, conversation: Conversation) -> bool:
    return (
        conversation.kind == "private"
        and person.internal
        and may_read(person, conversation)
        and person.id in conversation.owners
    )


def may_close_channel(person: Person, conversation: Conversation) -> PolicyDecision:
    """Fermer ou rouvrir. Le propriétaire de l'équipe ferme aussi un canal privé qu'il ne lit
    pas : la même réponse qu'une conversation inconnue pour tout autre non-membre."""
    team = conversation.team
    if not conversation.is_channel or team is None:
        return block("Conversation introuvable")
    owner = owns_team(person, team) or owns_channel(person, conversation)
    if not owner and not may_read(person, conversation):
        return block("Conversation introuvable")
    if conversation.general:
        return block("Le canal Général ne se ferme pas")
    if not owner:
        return block("Un propriétaire ferme le canal")
    if team.closed:
        return block("Rouvrez d'abord l'équipe")
    return allow()


def channel_heir(present: Sequence[Person]) -> uuid.UUID | None:
    """Canal privé sans propriétaire : son plus ancien membre interne. `present` : les membres,
    du plus ancien au plus récent. Personne : le canal se ferme."""
    return next((p.id for p in present if p.internal), None)


# Mentions de tous : `all` dans un groupe, `channel` et `team` dans un canal.
CALLS = ("all", "channel", "team")


def may_call(person: Person, conversation: Conversation, word: str) -> PolicyDecision:
    if not may_read(person, conversation):
        return block("Conversation introuvable")
    if conversation.kind == "group" and word == "all":
        return allow()
    team = conversation.team
    if not conversation.is_channel or team is None or word == "all":
        return block("Cette mention n'existe pas ici")
    if conversation.kind == "private":
        if word == "team":
            return block("Dans un canal privé, seul @canal existe")
        if owns_channel(person, conversation):
            return allow()
    if owns_team(person, team) or (team.kind == "shared" and team.members_call):
        return allow()
    return block("Ici, les propriétaires seuls préviennent tout le monde")


# Bandeau : une information générale tient en deux ou trois lignes.
BANNER_LENGTH = 280


def may_banner(person: Person, conversation: Conversation) -> PolicyDecision:
    """Publier un bandeau (RG-55) : les propriétaires d'un canal, tous les membres d'un groupe."""
    if not may_read(person, conversation):
        return block("Conversation introuvable")
    team = conversation.team
    if team is None:
        if conversation.kind == "group":
            return allow()
        return block("Pas de bandeau dans une conversation à deux")
    if owns_team(person, team) or owns_channel(person, conversation):
        return allow()
    return block("Dans un canal, ses propriétaires seuls publient un bandeau")


def may_remove_banner(
    person: Person, conversation: Conversation, *, author: uuid.UUID
) -> PolicyDecision:
    """Le retirer du haut de la conversation : son auteur, ou un propriétaire."""
    if not may_read(person, conversation):
        return block("Conversation introuvable")
    team = conversation.team
    if person.id == author:
        return allow()
    if team is not None and (owns_team(person, team) or owns_channel(person, conversation)):
        return allow()
    return block("Son auteur ou un propriétaire retire un bandeau")


# Notifications d'une conversation : tout, mentions et réponses, rien.
LEVELS = ("all", "mentions", "none")


def default_level(kind: str) -> str:
    return "mentions" if kind in CHANNELS else "all"


def notified(
    level: str, *, hidden: bool = False, named: bool, called: bool = False, replied: bool = False
) -> bool:
    """`named` : mentionnée en personne ; `called` : par une mention de tous. Un canal masqué ne
    prévient que d'une mention en personne."""
    if level == "none":
        return False
    if hidden:
        return named
    return level == "all" or named or called or replied


def may_pin(person: Person, conversation: Conversation) -> PolicyDecision:
    if not may_read(person, conversation):
        return block("Conversation introuvable")
    team = conversation.team
    if team is None:
        return allow()
    if owns_team(person, team) or owns_channel(person, conversation):
        return allow()
    if person.roles & (DIRECTION - {HEAD}):
        return allow()
    if HEAD in person.roles and (team.kind != "department" or team.department in person.heads):
        return allow()
    return block("Dans un canal, ses propriétaires et la direction épinglent un message")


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
