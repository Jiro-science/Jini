"""Messagerie (SPEC §6.L, ADR-0053) : conversations, messages et réglages de chacun.

- La **conversation** est le centre : privé, groupe et canal sont une même table.
- Le texte et le nom des fichiers sont **chiffrés** (`cipher.py`). `body` devient NULL à
  l'effacement : seul le rôle de purge le fait (ADR-0010) ; la ligne reste.
- Présence et « est en train d'écrire » n'ont aucune table : jamais enregistrés.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jini.db.base import Base
from jini.files.models import KINDS as FILE_KINDS
from jini.files.models import StoredFile
from jini.identity.models import User
from jini.organisation.models import Department
from jini.policies.messaging import REACTIONS


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))


class Team(Base):
    __tablename__ = "message_teams"
    __table_args__ = (
        CheckConstraint("kind IN ('company', 'department', 'shared')", name="kind_known"),
        CheckConstraint(
            "(kind = 'department') = (department_id IS NOT NULL)", name="department_when_needed"
        ),
        CheckConstraint("(kind = 'shared') = (name IS NOT NULL)", name="name_when_shared"),
        CheckConstraint(
            "color IN ('green', 'amber', 'blue', 'purple', 'orange', 'teal', 'navy')",
            name="color_known",
        ),
        CheckConstraint(
            "kind = 'shared' OR (logo_file_id IS NULL AND closed_at IS NULL)",
            name="managed_when_shared",
        ),
        CheckConstraint(
            "rule IN ('everyone', 'employees', 'shareholders', 'departments')", name="rule_known"
        ),
        CheckConstraint("rule IS NULL OR kind = 'shared'", name="rule_when_shared"),
        CheckConstraint(
            "(rule IS NOT DISTINCT FROM 'departments') = (cardinality(rule_departments) > 0)",
            name="departments_of_the_rule",
        ),
        # Une seule équipe de l'entreprise, une seule par pôle.
        Index(
            "uq_message_teams_company",
            "kind",
            unique=True,
            postgresql_where=text("kind = 'company'"),
        ),
    )

    id: Mapped[uuid.UUID] = _id()
    kind: Mapped[str] = mapped_column(String(16))
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Department.id), unique=True)
    # Équipe commune seulement : le nom d'un pôle se lit dans `departments`.
    name: Mapped[str | None] = mapped_column(String(80))
    # Équipe commune : réglée par ses propriétaires. Sans logo, l'initiale sur cette couleur.
    color: Mapped[str | None] = mapped_column(String(10))
    logo_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(StoredFile.id))
    members_create: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    members_call: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    # Équipe commune automatique (ADR-0056) ; vide : ses propriétaires ajoutent les personnes.
    rule: Mapped[str | None] = mapped_column(String(16))
    rule_departments: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid()), server_default=text("'{}'")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TeamExclusion(Base):
    """Personne que la direction exclut d'une équipe automatique, jusqu'à sa réintégration. Le
    « pourquoi » est au journal d'audit, pas ici."""

    __tablename__ = "message_team_exclusions"
    __table_args__ = (
        CheckConstraint(
            "(readmitted_at IS NULL) = (readmitted_by IS NULL)", name="readmission_whole"
        ),
        Index(
            "uq_message_team_exclusions_current",
            "team_id",
            "user_id",
            unique=True,
            postgresql_where=text("readmitted_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = _id()
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Team.id))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    excluded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    excluded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    readmitted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    readmitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TeamMember(Base):
    """Membre d'une équipe commune ; les autres équipes se déduisent des fonctions en cours. Entré
    par la règle (`by_rule`) : une trace, l'accès se juge sur la règle elle-même."""

    __tablename__ = "message_team_members"
    __table_args__ = (
        Index(
            "uq_message_team_members_present",
            "team_id",
            "user_id",
            unique=True,
            postgresql_where=text("removed_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = _id()
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Team.id))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    added_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    owner: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    by_rule: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        # `private` : canal privé, lu de ses seuls participants (RG-43).
        CheckConstraint("kind IN ('direct', 'group', 'channel', 'private')", name="kind_known"),
        CheckConstraint(
            "(kind IN ('channel', 'private')) = (team_id IS NOT NULL)", name="team_of_a_channel"
        ),
        CheckConstraint(
            "NOT general OR (kind = 'channel' AND closed_at IS NULL)", name="general_is_open"
        ),
        CheckConstraint(
            "closed_at IS NULL OR kind IN ('channel', 'private')", name="only_a_channel_closes"
        ),
        CheckConstraint("(kind = 'direct') = (direct_key IS NOT NULL)", name="key_of_a_direct"),
        # Un groupe sans nom s'affiche avec les prénoms de ses participants.
        CheckConstraint(
            "CASE WHEN kind = 'direct' THEN name IS NULL "
            "WHEN kind IN ('channel', 'private') THEN name IS NOT NULL ELSE true END",
            name="name_by_kind",
        ),
        CheckConstraint(
            "(shared_from IS NULL) = (shared_until IS NULL) "
            "AND (shared_from IS NULL OR kind = 'group')",
            name="share_in_a_group",
        ),
        Index(
            "uq_conversations_general",
            "team_id",
            unique=True,
            postgresql_where=text("general"),
        ),
    )

    id: Mapped[uuid.UUID] = _id()
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str | None] = mapped_column(String(80))
    team_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Team.id), index=True)
    # Canal « Général » d'une équipe : créé avec elle.
    general: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Les deux personnes, triées : une seule conversation privée par paire.
    direct_key: Mapped[str | None] = mapped_column(String(73), unique=True)
    # Groupe né d'une conversation à deux, avec son historique : lu jusqu'à ce message, dans la
    # conversation d'origine (jamais copié). Écrit à la création, jamais modifié.
    shared_from: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jini.conversations.id"), index=True
    )
    shared_until: Mapped[int | None] = mapped_column(BigInteger)
    # Canal fermé : lecture seule, jamais supprimé.
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Participant(Base):
    """Passage d'une personne dans une conversation privée, un groupe ou un canal privé. Un retour
    crée une nouvelle ligne."""

    __tablename__ = "conversation_participants"
    __table_args__ = (
        Index(
            "uq_conversation_participants_present",
            "conversation_id",
            "user_id",
            unique=True,
            postgresql_where=text("left_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = _id()
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Conversation.id))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    added_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Messages jusqu'à ce numéro : cachés à cette personne (historique non partagé). 0 : tout.
    hidden_until: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Dernier message à son arrivée, puis à son départ, et nom du groupe d'alors : une fois partie,
    # elle ne relit que ce qui s'est écrit entre les deux.
    joined_seq: Mapped[int | None] = mapped_column(BigInteger)
    left_seq: Mapped[int | None] = mapped_column(BigInteger)
    left_name: Mapped[str | None] = mapped_column(String(80))
    # Canal privé seulement.
    owner: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("kind IN ('text', 'file')", name="kind_known"),
        CheckConstraint("(pinned_at IS NULL) = (pinned_by IS NULL)", name="pinned_by_someone"),
        CheckConstraint("(body IS NULL) = (erased_at IS NOT NULL)", name="erased_without_body"),
        CheckConstraint("title IS NULL OR body IS NOT NULL", name="title_with_body"),
        CheckConstraint("title IS NULL OR thread_id IS NULL", name="title_on_topic"),
        CheckConstraint("priority IN ('normal', 'important', 'urgent')", name="priority_known"),
        CheckConstraint("card_kind IN ('expense', 'document', 'objective')", name="card_known"),
        CheckConstraint("(card_kind IS NULL) = (card_id IS NULL)", name="card_complete"),
        CheckConstraint("banner IN ('shown', 'past')", name="banner_known"),
        Index("ix_messages_conversation_seq", "conversation_id", "seq"),
        # Un seul bandeau à la fois en haut d'une conversation (RG-55).
        Index(
            "uq_messages_banner",
            "conversation_id",
            unique=True,
            postgresql_where=text("banner = 'shown'"),
        ),
        Index(
            "ix_messages_thread_seq",
            "thread_id",
            "seq",
            postgresql_where=text("thread_id IS NOT NULL"),
        ),
    )

    # Identifiant choisi par l'API : le texte chiffré lui est lié.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Conversation.id))
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    kind: Mapped[str] = mapped_column(String(16))
    body: Mapped[bytes | None] = mapped_column(LargeBinary)
    # Sujet d'un canal. La base l'efface avec le texte (déclencheur de la migration 0053).
    title: Mapped[bytes | None] = mapped_column(LargeBinary)
    reply_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jini.messages.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    erased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pinned_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    priority: Mapped[str] = mapped_column(String(16), server_default=text("'normal'"))
    # Carte (RG-40) : le type et l'identifiant seulement, relus avec les droits du lecteur.
    card_kind: Mapped[str | None] = mapped_column(String(16))
    card_id: Mapped[uuid.UUID | None] = mapped_column()
    # Premier message d'une suite de transferts : dit l'auteur d'origine.
    forwarded_from: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jini.messages.id"))
    # Bandeau : `shown` en haut de la conversation, `past` une fois remplacé ou retiré.
    banner: Mapped[str | None] = mapped_column(String(8))
    # Ancienne réponse rangée sous un message (avant l'ADR-0060) : lue, jamais plus écrite.
    thread_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jini.messages.id"))


class MessageVersion(Base):
    """Texte remplacé par une correction : montré à personne, effacé après 30 jours."""

    __tablename__ = "message_versions"
    __table_args__ = (CheckConstraint("title IS NULL OR body IS NOT NULL", name="title_with_body"),)

    id: Mapped[uuid.UUID] = _id()
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Message.id), index=True)
    body: Mapped[bytes | None] = mapped_column(LargeBinary)
    title: Mapped[bytes | None] = mapped_column(LargeBinary)
    replaced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    erased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Attachment(Base):
    """Image ou fichier d'un message, chiffré dans le bucket privé. Hors de `files` : un fichier
    de message s'efface, un justificatif jamais."""

    __tablename__ = "message_attachments"
    __table_args__ = (
        CheckConstraint(f"kind IN {FILE_KINDS}", name="kind_known"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        CheckConstraint(
            "(erased_at IS NULL) = (file_key IS NOT NULL) "
            "AND (erased_at IS NULL) = (name IS NOT NULL)",
            name="erased_without_key",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    # NULL tant que le message n'est pas envoyé : visible de la seule personne qui l'a déposé.
    message_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Message.id), index=True)
    storage_key: Mapped[str] = mapped_column(String(128), unique=True)
    # Clé du fichier et nom d'origine, chiffrés.
    file_key: Mapped[bytes | None] = mapped_column(LargeBinary)
    name: Mapped[bytes | None] = mapped_column(LargeBinary)
    kind: Mapped[str] = mapped_column(String(8))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    erased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Mention(Base):
    __tablename__ = "message_mentions"

    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Message.id), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), primary_key=True)
    # Par @tous, @canal ou @équipe, pas en personne.
    everyone: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class Reaction(Base):
    """Une réaction retirée garde sa ligne (`active` à faux) : le rôle applicatif n'efface rien."""

    __tablename__ = "message_reactions"
    __table_args__ = (CheckConstraint(f"reaction IN {REACTIONS}", name="reaction_known"),)

    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Message.id), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), primary_key=True)
    reaction: Mapped[str] = mapped_column(String(16), primary_key=True)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    # Pour le fil d'activité ; vide pour une réaction d'avant l'étape F3.
    reacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConversationState(Base):
    """Ce qu'une personne a lu, et comment elle range la conversation."""

    __tablename__ = "conversation_states"
    __table_args__ = (
        CheckConstraint("notify IN ('all', 'mentions', 'none')", name="notify_known"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(Conversation.id), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), primary_key=True)
    read_until: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    # Vide : le choix par défaut du genre de conversation (`policies.messaging.default_level`).
    notify: Mapped[str | None] = mapped_column(String(10))
    # Lue seulement par la version précédente du code ; à retirer dans une livraison ultérieure.
    muted: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Canal masqué pour soi.
    hidden: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    pinned: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    unread: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class MessageRead(Base):
    """Lecture d'une suite de messages, et quand (« Vu par », ADR-0063). L'heure s'efface après 30
    jours. `shown` est faux pour ce qui a été lu pendant que la personne ne disait pas ses
    lectures : compté dans les coches, jamais montré à son nom."""

    __tablename__ = "message_reads"
    __table_args__ = (
        CheckConstraint("read_from < read_until", name="range"),
        Index("ix_message_reads_reader", "conversation_id", "user_id", "read_until"),
        Index("ix_message_reads_timed", "read_at", postgresql_where=text("read_at IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = _id()
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Conversation.id))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    # Messages d'un numéro plus grand que `read_from`, jusqu'à `read_until` compris.
    read_from: Mapped[int] = mapped_column(BigInteger)
    read_until: Mapped[int] = mapped_column(BigInteger)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    shown: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class ThreadState(Base):
    """Jusqu'où une personne a lu un fil."""

    __tablename__ = "message_thread_states"

    root_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Message.id), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), primary_key=True)
    read_until: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))


class Poll(Base):
    """Sondage : la question est le texte du message."""

    __tablename__ = "message_polls"

    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Message.id), primary_key=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PollOption(Base):
    __tablename__ = "message_poll_options"
    __table_args__ = (UniqueConstraint("message_id", "id"),)

    # Identifiant choisi par l'API : le texte chiffré lui est lié. NULL une fois effacé.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Poll.message_id))
    position: Mapped[int] = mapped_column(Integer)
    label: Mapped[bytes | None] = mapped_column(LargeBinary)


class PollVote(Base):
    """Une réponse par personne : la clé le garantit, même pour deux envois simultanés."""

    __tablename__ = "message_poll_votes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["message_id", "option_id"],
            [PollOption.message_id, PollOption.id],
            name="option_of_the_poll",
        ),
    )

    message_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), primary_key=True)
    # Vide : réponse retirée. La ligne reste, sans dire ce qui avait été choisi.
    option_id: Mapped[uuid.UUID | None] = mapped_column()
    voted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SavedMessage(Base):
    """Message gardé pour plus tard, par une personne et pour elle seule."""

    __tablename__ = "saved_messages"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), primary_key=True)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Message.id), primary_key=True)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ScheduledMessage(Base):
    """Envoi prévu (#195). Son identifiant sera celui du message : il ne part jamais deux fois."""

    __tablename__ = "scheduled_messages"
    __table_args__ = (
        CheckConstraint(
            "state IN ('waiting', 'sent', 'late', 'refused', 'cancelled')", name="state_known"
        ),
        CheckConstraint(
            "(body IS NULL) = (state IN ('sent', 'cancelled'))", name="body_until_settled"
        ),
        CheckConstraint("(settled_at IS NULL) = (state = 'waiting')", name="settled_once"),
        CheckConstraint("priority IN ('normal', 'important', 'urgent')", name="priority_known"),
        Index(
            "ix_scheduled_messages_waiting", "send_at", postgresql_where=text("state = 'waiting'")
        ),
        Index("ix_scheduled_messages_author", "author_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Conversation.id))
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    thread_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Message.id))
    # Chiffré comme un message ; vidé dès qu'il est parti ou annulé.
    body: Mapped[bytes | None] = mapped_column(LargeBinary)
    priority: Mapped[str] = mapped_column(String(16), server_default=text("'normal'"))
    send_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(16), server_default=text("'waiting'"))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Reminder(Base):
    """« Me le rappeler » : un seul rappel par personne et par message, pour elle seule."""

    __tablename__ = "message_reminders"
    __table_args__ = (
        CheckConstraint("state IN ('waiting', 'due', 'done')", name="state_known"),
        Index(
            "ix_message_reminders_waiting", "remind_at", postgresql_where=text("state = 'waiting'")
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), primary_key=True)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Message.id), primary_key=True)
    remind_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(16), server_default=text("'waiting'"))


class MessagingPreference(Base):
    __tablename__ = "messaging_preferences"
    __table_args__ = (
        CheckConstraint("(status IS NULL) = (status_until IS NULL)", name="status_ends"),
        CheckConstraint("activity_read_at > '2020-01-01 00:00:00+00'", name="activity_read_sane"),
        CheckConstraint("density IN ('airy', 'compact')", name="density_known"),
        CheckConstraint("opening IN ('last_read', 'newest')", name="opening_known"),
        CheckConstraint(
            "folded <@ ARRAY['quick', 'favorites', 'talks']::varchar[]", name="folded_known"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), primary_key=True)
    read_receipts: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    show_typing: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    # Dernier message arrivé sur un de ses appareils : un numéro, jamais une heure (« En ligne »
    # reste sans historique).
    received_until: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    # Écrire et lire, à sa façon, sur tous ses appareils (porteur, 23/12/2026). « Entrée » ne vaut
    # qu'avec un vrai clavier : au téléphone, elle va toujours à la ligne.
    enter_sends: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    density: Mapped[str] = mapped_column(String(10), server_default=text("'airy'"))
    opening: Mapped[str] = mapped_column(String(10), server_default=text("'last_read'"))
    show_excerpt: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    show_time: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    # Sections repliées de la liste.
    folded: Mapped[list[str]] = mapped_column(ARRAY(String(10)), server_default=text("'{}'"))
    # Statut personnalisé, chiffré : le nouveau écrase l'ancien, sans historique.
    status: Mapped[bytes | None] = mapped_column(LargeBinary)
    status_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Fil d'activité « lu jusqu'à » : le fil lui-même n'est pas enregistré.
    activity_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PushSubscription(Base):
    """Appareil qui reçoit les notifications. Une adresse n'appartient qu'à la dernière personne
    qui l'a enregistrée. `kind` dit quel service la joint : « web » (Web Push) aujourd'hui,
    « expo » réservé à l'application mobile, sans les clés propres au Web Push."""

    __tablename__ = "push_subscriptions"
    __table_args__ = (
        CheckConstraint("kind IN ('web', 'expo')", name="kind_known"),
        CheckConstraint(
            "kind <> 'web' OR (public_key IS NOT NULL AND auth_secret IS NOT NULL)",
            name="web_has_keys",
        ),
    )

    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id), index=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    kind: Mapped[str] = mapped_column(String(10), server_default=text("'web'"))
    public_key: Mapped[bytes | None] = mapped_column(LargeBinary)
    auth_secret: Mapped[bytes | None] = mapped_column(LargeBinary)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    # Session qui l'a enregistré : il se tait quand elle se ferme. Sans clé étrangère, car les
    # sessions anciennes sont purgées.
    session_id: Mapped[uuid.UUID | None] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MessageReport(Base):
    """Message signalé (RG-41). La raison est chiffrée comme un message."""

    __tablename__ = "message_reports"
    __table_args__ = (
        CheckConstraint("(closed_at IS NULL) = (closed_by IS NULL)", name="closed_by_someone"),
        # Un an après la clôture, le motif et la suite sont effacés ; la ligne reste.
        CheckConstraint(
            "CASE WHEN erased_at IS NULL "
            "THEN reason IS NOT NULL AND (closed_at IS NULL) = (outcome IS NULL) "
            "ELSE closed_at IS NOT NULL AND reason IS NULL AND outcome IS NULL END",
            name="closed_with_outcome",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Message.id), index=True)
    reporter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    reason: Mapped[bytes | None] = mapped_column(LargeBinary)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    # Suite donnée, chiffrée.
    outcome: Mapped[bytes | None] = mapped_column(LargeBinary)
    erased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReportedMessage(Base):
    """Messages transmis avec le signalement : figés à cet instant, jamais plus."""

    __tablename__ = "message_report_items"

    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(MessageReport.id), primary_key=True)
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(Message.id), primary_key=True, index=True
    )
