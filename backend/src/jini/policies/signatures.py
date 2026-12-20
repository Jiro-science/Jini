"""Signature électronique (SPEC §6.H, lot 6, D8, D15, D46) : circuit d'une demande de signature.

Porteur, 18/11/2026 : « fais quelque chose de très bien, comme les meilleures applications du
marché ». Le circuit suit les usages de ces applications :
- une **demande** (enveloppe) porte un document PDF figé par son empreinte SHA-256, des
  **signataires** internes (comptes Jini) ou externes (adresse mail), dans un **ordre** (chacun
  son tour) ou **en parallèle**, et une **échéance** ;
- un signataire signe ou **refuse avec un motif** ; un refus clôt la demande ;
- l'émetteur peut **annuler** une demande non terminée, avec un motif ;
- la demande est **terminée** quand tous ont signé ; **expirée** à l'échéance sans tout cela.

Preuves exigées au moment de signer (vérifiées par la route, rappelées ici) :
- signataire interne : authentification récente avec second facteur (Zitadel) ;
- signataire externe : code à usage unique reçu par mail ; nombre d'essais et durée de validité
  réglables (`signature_otp_attempts`, `signature_otp_minutes` ; 5 essais, 10 minutes par
  défaut) ;
- toujours : consentement explicite au texte exact affiché, et empreinte du document inchangée.
Interface pure ; tests/test_policies_signatures.py en est la spécification (D24).
"""

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from jini.policies.amounts import in_words, xaf
from jini.policies.common import PolicyDecision, allow, block

# Valeurs par défaut ; les réglages courants les remplacent (porteur, 18/11/2026).
OTP_ATTEMPTS = 5
OTP_LIFETIME = timedelta(minutes=10)
MAX_DAYS = 90
# Texte exact du consentement, horodaté et empreint avec chaque signature.
CONSENT_TEXT = (
    "Je reconnais avoir lu le document identifié par l'empreinte {digest} et je le signe "
    "électroniquement. Je sais que cette signature m'engage comme une signature manuscrite."
)


class SignerStatus(StrEnum):
    WAITING = "waiting"  # pas encore son tour (ordre)
    TO_SIGN = "to_sign"
    SIGNED = "signed"
    DECLINED = "declined"


class RequestStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    DECLINED = "declined"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


@dataclass(frozen=True)
class Signer:
    id: uuid.UUID
    order: int
    signed_at: datetime | None = None
    declined_at: datetime | None = None


@dataclass(frozen=True)
class Request:
    sequential: bool
    signers: tuple[Signer, ...]
    expires_at: datetime
    cancelled_at: datetime | None = None


def status(request: Request, now: datetime) -> RequestStatus:
    if request.cancelled_at is not None:
        return RequestStatus.CANCELLED
    if any(s.declined_at is not None for s in request.signers):
        return RequestStatus.DECLINED
    if request.signers and all(s.signed_at is not None for s in request.signers):
        return RequestStatus.COMPLETED
    if now >= request.expires_at:
        return RequestStatus.EXPIRED
    return RequestStatus.IN_PROGRESS


def signer_status(request: Request, signer: Signer, now: datetime) -> SignerStatus:
    if signer.signed_at is not None:
        return SignerStatus.SIGNED
    if signer.declined_at is not None:
        return SignerStatus.DECLINED
    if status(request, now) is not RequestStatus.IN_PROGRESS:
        return SignerStatus.WAITING
    if request.sequential:
        earlier = [s for s in request.signers if s.order < signer.order]
        if any(s.signed_at is None for s in earlier):
            return SignerStatus.WAITING
    return SignerStatus.TO_SIGN


def may_act(request: Request, signer_id: uuid.UUID, now: datetime) -> PolicyDecision:
    """Signer ou refuser : seulement le signataire désigné, à son tour, demande en cours."""
    signer = next((s for s in request.signers if s.id == signer_id), None)
    if signer is None:
        return block("Vous n'êtes pas signataire de ce document")
    current = signer_status(request, signer, now)
    if current is SignerStatus.SIGNED:
        return block("Vous avez déjà signé")
    if current is SignerStatus.DECLINED:
        return block("Vous avez refusé de signer")
    if status(request, now) is not RequestStatus.IN_PROGRESS:
        return block("Cette demande n'est plus en cours")
    if current is SignerStatus.WAITING:
        return block("Ce n'est pas encore votre tour")
    return allow({signer_id})


def may_cancel(
    request: Request, sender: uuid.UUID, actor: uuid.UUID, now: datetime
) -> PolicyDecision:
    if actor != sender:
        return block("Seul l'émetteur annule sa demande")
    if status(request, now) is not RequestStatus.IN_PROGRESS:
        return block("Cette demande n'est plus en cours")
    return allow()


def valid_setup(
    signers: list[tuple[uuid.UUID | None, str | None]],
    sender: uuid.UUID,
    starts: datetime,
    expires_at: datetime,
    max_days: int = MAX_DAYS,
) -> str | None:
    """Motif de refus d'une nouvelle demande, ou None. Un signataire est un compte ou une
    adresse ; jamais deux fois le même ; de 1 à 20 signataires ; échéance d'un jour au plus tôt,
    `max_days` au plus tard (réglage)."""
    if not 1 <= len(signers) <= 20:
        return "De 1 à 20 signataires"
    keys = [str(u) if u is not None else (e or "").strip().lower() for u, e in signers]
    if any(not k for k in keys):
        return "Il manque une personne ou une adresse mail"
    if len(set(keys)) != len(keys):
        return "La même personne est choisie deux fois"
    if not starts + timedelta(days=1) <= expires_at <= starts + timedelta(days=max_days):
        return f"La date limite doit être entre demain et dans {max_days} jours"
    return None


def otp_usable(
    issued_at: datetime,
    attempts: int,
    used: bool,
    now: datetime,
    max_attempts: int = OTP_ATTEMPTS,
    lifetime: timedelta = OTP_LIFETIME,
) -> bool:
    """Un code à usage unique : non utilisé, sous le nombre d'essais, dans sa durée de vie."""
    return not used and attempts < max_attempts and now < issued_at + lifetime


def consent(digest: str) -> str:
    return CONSENT_TEXT.format(digest=digest)


# --- Champs à remplir par les signataires (porteur, 18/11/2026 : « les remplir et les signer ») ---
#
# L'émetteur définit, pour chaque signataire, des champs : texte libre, date, case à cocher, ou
# mention à recopier à l'identique (« Lu et approuvé »). Chacun remplit les siens au moment de
# signer ; les valeurs sont gravées dans le document scellé et reprises dans le certificat.

# Écrits par Jini au moment de signer : jamais tapés à la main par une personne de Jini.
AUTO_KINDS = ("full_name", "email", "signing_date")
# Remplis par le signataire, contrôlés selon leur type.
INPUT_KINDS = (
    "text",
    "date",
    "checkbox",
    "mention",
    "signature",
    "address",
    "number",
    "amount",
    "phone",
    "id_number",
)
FIELD_KINDS = INPUT_KINDS + AUTO_KINDS
MAX_AMOUNT = 999_999_999_999
_NUMBER = re.compile(r"^-?\d[\d \u00a0\u202f]*([.,]\d+)?$")
_PHONE = re.compile(r"^\+?[\d ]{6,20}$")
_ID_NUMBER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 /.\-]{1,39}$")
MAX_FIELDS = 10
MAX_VALUE = 200

# Signature dessinée : des traits « x,y x,y;x,y … » en entiers, sur un cadre de 1000 par 400.
PAD = (1000, 400)
MAX_DRAWING = 8000
_STROKE = r"\d{1,4},\d{1,4}(?: \d{1,4},\d{1,4})*"
_DRAWING = re.compile(rf"^{_STROKE}(?:;{_STROKE})*$")


@dataclass(frozen=True)
class Place:
    """Page (à partir de 1) et rectangle en fractions de la page vue, depuis le haut à gauche."""

    page: int
    x: float
    y: float
    width: float
    height: float


def valid_place(place: Place, pages: int) -> str | None:
    if not 1 <= place.page <= pages:
        return "Un champ est posé sur une page qui n'existe pas"
    inside = place.x >= 0 and place.y >= 0 and place.width >= 0.01 and place.height >= 0.005
    if not (inside and place.x + place.width <= 1 and place.y + place.height <= 1):
        return "Un champ dépasse de la page"
    return None


def strokes(drawing: str) -> list[list[tuple[int, int]]]:
    """Points de chaque trait d'une signature déjà vérifiée."""
    return [
        [(int(x), int(y)) for x, y in (point.split(",") for point in stroke.split(" "))]
        for stroke in drawing.split(";")
    ]


def valid_drawing(drawing: str) -> bool:
    """Tracé bien formé, dans son cadre, et qui ressemble à un geste (pas un simple point)."""
    if len(drawing) > MAX_DRAWING or not _DRAWING.match(drawing):
        return False
    points = [p for stroke in strokes(drawing) for p in stroke]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (
        len(points) >= 4
        and max(xs) <= PAD[0]
        and max(ys) <= PAD[1]
        and max(max(xs) - min(xs), max(ys) - min(ys)) >= 60
    )


@dataclass(frozen=True)
class Field:
    id: uuid.UUID
    label: str
    kind: str
    required: bool = True
    expected: str | None = None  # mention exacte à recopier


def valid_field(label: str, kind: str, expected: str | None) -> str | None:
    if kind not in FIELD_KINDS:
        return "Type de champ inconnu"
    if not 2 <= len(label.strip()) <= 80:
        return "Un champ a un intitulé de 2 à 80 caractères"
    if kind == "mention" and not (expected and 2 <= len(expected.strip()) <= 120):
        return "Une mention indique le texte exact à recopier"
    return None


def check_values(
    fields: list[Field], values: dict[str, str], declared_name: bool = False
) -> tuple[dict[uuid.UUID, str], str | None]:
    """Valeurs normalisées par champ, ou un motif de refus. Une valeur inconnue est refusée.

    `declared_name` : signataire extérieur. Seule son adresse est prouvée, par le code reçu ; son
    nom, prérempli avec celui saisi par l'émetteur, est confirmé ou corrigé par lui."""
    fields = [
        f for f in fields if f.kind not in AUTO_KINDS or (declared_name and f.kind == "full_name")
    ]
    known = {str(f.id) for f in fields}
    if set(values) - known:
        return {}, "Champ inconnu"
    result: dict[uuid.UUID, str] = {}
    for field in fields:
        raw = (values.get(str(field.id)) or "").strip()
        if not raw:
            if field.required:
                return {}, f"Champ obligatoire : {field.label}"
            continue
        if field.kind == "signature":
            if not valid_drawing(raw):
                return {}, f"Dessinez votre signature : {field.label}"
            result[field.id] = raw
            continue
        if len(raw) > MAX_VALUE:
            return {}, f"Valeur trop longue : {field.label}"
        if field.kind == "date":
            try:
                datetime.strptime(raw, "%Y-%m-%d")
            except ValueError:
                return {}, f"Date invalide : {field.label}"
        if field.kind == "number" and not _NUMBER.match(raw):
            return {}, f"Nombre invalide : {field.label}"
        if field.kind == "full_name" and not 2 <= len(raw) <= 120:
            return {}, f"Nom invalide : {field.label}"
        if field.kind == "phone" and not _PHONE.match(raw):
            return {}, f"Numéro de téléphone invalide : {field.label}"
        if field.kind == "id_number" and not _ID_NUMBER.match(raw):
            return {}, f"Numéro invalide : {field.label}"
        if field.kind == "amount":
            # Le franc CFA n'a pas de centimes : un entier, écrit en chiffres et en lettres.
            digits = re.sub(r"[\s.]", "", raw.removesuffix("FCFA").removesuffix("XAF"))
            if not (digits.isascii() and digits.isdigit() and 0 < int(digits) <= MAX_AMOUNT):
                return {}, f"Montant invalide (en FCFA, sans centimes) : {field.label}"
            raw = f"{xaf(int(digits))} FCFA ({in_words(int(digits))} francs CFA)"
        if field.kind == "checkbox":
            if raw not in ("oui", "non"):
                return {}, f"Case à cocher invalide : {field.label}"
            if field.required and raw != "oui":
                return {}, f"Case à cocher obligatoire : {field.label}"
        if field.kind == "mention" and " ".join(raw.split()) != " ".join(
            (field.expected or "").split()
        ):
            return {}, f"Recopiez exactement la mention : {field.expected}"
        result[field.id] = raw
    return result, None


def auto_values(fields: list[Field], name: str, email: str, signed_on: str) -> dict[uuid.UUID, str]:
    """Valeurs que Jini écrit lui-même : nom et adresse du signataire, date de signature."""
    source = {"full_name": name, "email": email, "signing_date": signed_on}
    return {f.id: source[f.kind] for f in fields if f.kind in AUTO_KINDS and source[f.kind]}
