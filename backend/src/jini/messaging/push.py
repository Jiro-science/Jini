"""Notifications sur l'appareil (Web Push, SPEC §4.10, ADR-0053).

Le contenu (nom de l'expéditeur et début du message) est chiffré jusqu'à l'appareil par
`http_ece` (RFC 8291) ; le service de Google, Apple ou Mozilla ne voit que l'adresse de l'appareil.
L'envoi est signé (VAPID, RFC 8292) par `joserfc`.

Menace : l'adresse d'un appareil vient du navigateur, donc de l'utilisateur. Seuls les services
connus sont joints, en https, sans redirection : le serveur n'appelle jamais une adresse choisie
par une personne (SSRF).
"""

import base64
import json
import logging
import os
import re
import time
import uuid
from collections.abc import Callable
from datetime import datetime
from functools import lru_cache
from typing import Any, NamedTuple
from urllib.parse import urlsplit

import http_ece
import httpx2 as httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from joserfc import jwt
from joserfc.jwk import ECKey
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from jini.config import Settings
from jini.messaging import service, threads
from jini.messaging.access import one_line
from jini.messaging.models import (
    Conversation,
    ConversationState,
    Mention,
    Message,
    PushSubscription,
)
from jini.policies import messaging as policy

logger = logging.getLogger("jini.messaging")

ALLOWED_HOSTS = re.compile(
    r"(fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com"
    r"|([a-z0-9-]+\.)*push\.apple\.com|([a-z0-9-]+\.)+notify\.windows\.com)"
)
# P-256 est imposée par les normes du Web Push (RFC 8291 et RFC 8292) : aucun navigateur n'en
# accepte une autre.
CURVE = (
    ec.SECP256R1()
)  # nosemgrep: python.cryptography.security.insufficient-ec-key-size.insufficient-ec-key-size
PREVIEW = 120
# Un message garde son intérêt un jour ; ensuite l'appareil éteint ne le reçoit plus.
TTL_SECONDS = 24 * 3600
TIMEOUT_SECONDS = 5
GONE = {404, 410}
# Par personne : au-delà, le plus ancien est coupé.
MAX_DEVICES = 10
# Pour un message : des services lents n'occupent ni l'API ni le worker plus longtemps.
SENDING_SECONDS = 30


def allowed_endpoint(endpoint: str) -> bool:
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    return (
        # Ni espace ni caractère de contrôle : l'adresse serait refusée à l'envoi.
        re.fullmatch(r"[!-~]+", endpoint) is not None
        and parts.scheme == "https"
        and port in (None, 443)
        and parts.username is None
        and parts.password is None
        and ALLOWED_HOSTS.fullmatch(parts.hostname or "") is not None
    )


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


@lru_cache(maxsize=2)
def _vapid_key(raw: str) -> ec.EllipticCurvePrivateKey:
    """Clé privée P-256 (32 octets en base64url)."""
    return ec.derive_private_key(int.from_bytes(unb64(raw)), CURVE)


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def public_key(settings: Settings) -> str | None:
    """Clé publique donnée au navigateur ; None : notifications non configurées."""
    if settings.push_vapid_private_key is None:
        return None
    return b64(_point(_vapid_key(settings.push_vapid_private_key.get_secret_value()).public_key()))


def valid_device_keys(device_key: bytes, auth_secret: bytes) -> bool:
    if len(auth_secret) != 16:
        return False
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(CURVE, device_key)
    except ValueError:
        return False
    return True


def encrypt(payload: bytes, device_key: bytes, auth_secret: bytes) -> bytes:
    sealed: bytes = http_ece.encrypt(
        payload,
        salt=os.urandom(16),
        private_key=ec.generate_private_key(CURVE),
        dh=device_key,
        auth_secret=auth_secret,
        version="aes128gcm",
    )
    return sealed


def authorization(settings: Settings, endpoint: str) -> str:
    secret = settings.push_vapid_private_key
    if secret is None:
        raise RuntimeError("JINI_PUSH_VAPID_PRIVATE_KEY manquant")
    key = _vapid_key(secret.get_secret_value())
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    parts = urlsplit(endpoint)
    claims = {
        "aud": f"{parts.scheme}://{parts.netloc}",
        "exp": int(time.time()) + 12 * 3600,
        "sub": settings.app_url if settings.app_url.startswith("https://") else "https://localhost",
    }
    token = jwt.encode({"alg": "ES256", "typ": "JWT"}, claims, ECKey.import_key(pem))
    return f"vapid t={token}, k={public_key(settings)}"


def plain(body: str, names: dict[uuid.UUID, str]) -> str:
    """Début du message, sur une ligne, mentions remplacées par les noms."""
    text = service.with_names(body, names, "Ancien compte")
    text = one_line(re.sub(r"[*_]{1,2}(?=\S)|(?<=\S)[*_]{1,2}", "", text))
    return text if len(text) <= PREVIEW else text[: PREVIEW - 1].rstrip() + "…"


def silence(
    db: Session, user_id: uuid.UUID, at: datetime, session_id: uuid.UUID | None = None
) -> None:
    """Coupe les appareils d'une personne : tous, ou ceux d'une session qui se ferme. Un téléphone
    perdu ne montre plus le début des messages."""
    chosen = [PushSubscription.user_id == user_id, PushSubscription.active]
    values: dict[str, Any] = {"active": False, "updated_at": at}
    if session_id is not None:
        chosen.append(PushSubscription.session_id == session_id)
    else:
        # Coupé partout : sans session, il ne reprend pas tout seul (`may_resume`).
        chosen.pop()
        values["session_id"] = None
    db.execute(update(PushSubscription).where(*chosen).values(**values))


def may_resume(db: Session, endpoint: str) -> bool:
    """Un appareil connu reprend à la connexion suivante, sauf s'il a été coupé partout : une page
    encore ouverte sur un téléphone volé ne le réactive pas."""
    row = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    return row is not None and (row.active or row.session_id is not None)


def keep_latest(db: Session, user_id: uuid.UUID, at: datetime) -> None:
    kept = (
        select(PushSubscription.id)
        .where(PushSubscription.user_id == user_id, PushSubscription.active)
        .order_by(PushSubscription.updated_at.desc(), PushSubscription.id)
        .limit(MAX_DEVICES)
    )
    db.execute(
        update(PushSubscription)
        .where(
            PushSubscription.user_id == user_id,
            PushSubscription.active,
            PushSubscription.id.not_in(kept),
        )
        .values(active=False, updated_at=at)
    )


def recipients(db: Session, message: Message, at: datetime) -> set[uuid.UUID]:
    """Les lecteurs, sauf l'auteur, selon le choix de chacun pour cette conversation. Dans un
    canal, par défaut comme sur Teams : les personnes mentionnées, ou à qui l'on répond."""
    row = db.get_one(Conversation, message.conversation_id)
    readers = service.readers(db, message.conversation_id, at) - {message.author_id}
    everyone = {
        uid: by_all
        for uid, by_all in db.execute(
            select(Mention.user_id, Mention.everyone).where(Mention.message_id == message.id)
        )
    }
    replied: set[uuid.UUID] = set()
    if message.reply_to is not None:
        replied |= set(db.scalars(select(Message.author_id).where(Message.id == message.reply_to)))
    if message.thread_id is not None:
        replied |= threads.followers(db, message.thread_id)
    chosen = {
        s.user_id: s
        for s in db.scalars(
            select(ConversationState).where(
                ConversationState.conversation_id == message.conversation_id,
                ConversationState.user_id.in_(readers),
            )
        )
    }

    def told(uid: uuid.UUID) -> bool:
        state = chosen.get(uid)
        return policy.notified(
            (state and state.notify) or policy.default_level(row.kind),
            hidden=state is not None and state.hidden,
            named=everyone.get(uid) is False,
            called=uid in everyone,
            replied=uid in replied,
        )

    return {uid for uid in readers if told(uid)}


def send_message(
    engine: Engine,
    settings: Settings,
    message_id: uuid.UUID,
    *,
    title: str,
    preview: str,
    at: datetime,
    transport: httpx.BaseTransport | None = None,
) -> int:
    """Après la réponse à l'auteur. Un échec n'est jamais bloquant : le message est dans Jini."""
    if settings.push_vapid_private_key is None:
        return 0
    with Session(engine) as db:
        message = db.get(Message, message_id)
        if message is None or message.deleted_at is not None:
            return 0
        conversation = message.conversation_id
        opens = f"{conversation}:{message.thread_id}" if message.thread_id else str(conversation)
        people = recipients(db, message, at)
    content = {"title": title, "body": preview, "path": f"/messagerie#{opens}", "tag": opens}
    return deliver(engine, settings, people, content, at, transport)


def send_personal(
    engine: Engine,
    settings: Settings,
    user_id: uuid.UUID,
    *,
    title: str,
    preview: str,
    opens: str | None,
    at: datetime,
    transport: httpx.BaseTransport | None = None,
) -> int:
    """Rappel ou envoi non parti : aux appareils de cette personne seulement."""
    if settings.push_vapid_private_key is None:
        return 0
    path = f"/messagerie#{opens}" if opens else "/messagerie"
    content = {"title": title, "body": preview, "path": path, "tag": f"later:{opens or ''}"}
    return deliver(engine, settings, {user_id}, content, at, transport)


class Device(NamedTuple):
    id: uuid.UUID
    kind: str
    endpoint: str
    public_key: bytes | None
    auth_secret: bytes | None


def _send_web(
    client: httpx.Client, settings: Settings, device: Device, payload: bytes
) -> int | None:
    """Web Push : le statut rendu, ou None si l'appareil ne peut pas être joint."""
    if (
        device.public_key is None
        or device.auth_secret is None
        or not allowed_endpoint(device.endpoint)
    ):
        return None
    response = client.post(
        device.endpoint,
        content=encrypt(payload, device.public_key, device.auth_secret),
        headers={
            "Authorization": authorization(settings, device.endpoint),
            "Content-Encoding": "aes128gcm",
            "TTL": str(TTL_SECONDS),
            "Urgency": "high",
        },
    )
    return response.status_code


# Un service d'envoi par type d'appareil. L'application mobile ajoutera « expo » ici : ni la table,
# ni les règles de `deliver` ne changent.
SENDERS: dict[str, Callable[[httpx.Client, Settings, Device, bytes], int | None]] = {
    "web": _send_web
}


def deliver(
    engine: Engine,
    settings: Settings,
    people: set[uuid.UUID],
    content: dict[str, Any],
    at: datetime,
    transport: httpx.BaseTransport | None,
) -> int:
    """Seul passage vers un appareil, quel que soit le service. Un compte bloqué ou désactivé, ou
    sans droit à la messagerie, ne reçoit rien, même si l'appelant l'a oublié."""
    with Session(engine) as db:
        allowed = [uid for uid, p in service.people(db, people, at).items() if p.member]
        devices = [
            Device(d.id, d.kind, d.endpoint, d.public_key, d.auth_secret)
            for d in db.scalars(
                select(PushSubscription).where(
                    PushSubscription.active, PushSubscription.user_id.in_(allowed)
                )
            )
        ]
    if not devices:
        return 0
    payload = json.dumps(content, ensure_ascii=False).encode()
    sent, gone = 0, []
    deadline = time.monotonic() + SENDING_SECONDS
    with httpx.Client(
        timeout=TIMEOUT_SECONDS, follow_redirects=False, transport=transport
    ) as client:
        for device in devices:
            if time.monotonic() > deadline:
                logger.warning("Notifications interrompues : services trop lents")
                break
            send = SENDERS.get(device.kind)
            if send is None:
                continue
            try:
                status = send(client, settings, device, payload)
            except Exception as exc:  # Un appareil fautif ne prive pas les suivants.
                logger.warning("Notification non envoyée : %s", type(exc).__name__)
                continue
            if status in GONE:
                gone.append(device.id)
            elif status is not None and 200 <= status < 300:
                sent += 1
            elif status is not None:
                logger.warning("Notification refusée : statut %d", status)
    if gone:
        with Session(engine) as db, db.begin():
            db.execute(
                update(PushSubscription)
                .where(PushSubscription.id.in_(gone))
                .values(active=False, updated_at=at)
            )
    return sent
