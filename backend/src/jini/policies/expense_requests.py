"""Demandes de dépense (SPEC §5.3, §6.C, RG-61 à RG-68, ADR-0066) : demander avant de dépenser.

Demande → accord → réservation → paiement(s) → justificatifs → clôture.

- L'**accord** suit le circuit des dépenses (`policies.expenses`), conflit d'intérêts compris.
- Chaque **versement** est une dépense liée, d'accord hérité ; leur total ne dépasse jamais le
  montant accordé plus la marge. Au-delà, un **surplus** est une nouvelle demande liée.
- **Engagé** = accordé moins les dépenses liées ; rien une fois la demande clôturée ou expirée.
- Une **avance de frais** se justifie après l'achat : le reste est rendu, le manque complété.
Interface pure ; tests/test_policies_expense_requests.py en est la spécification.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_DOWN, Decimal
from enum import StrEnum

from jini.policies.common import PolicyDecision, allow, block
from jini.policies.expenses import ExpenseStatus

ZERO = Decimal(0)
# Rappel au demandeur avant l'expiration.
EXPIRY_NOTICE_DAYS = 7
# Un versement prévu s'annonce une semaine avant.
INSTALLMENT_NOTICE_DAYS = 7
MAX_INSTALLMENTS = 12


class Funding(StrEnum):
    """« Qui paie ? »"""

    COMPANY = "company"  # l'entreprise paie directement
    ADVANCE = "advance"  # avance de frais, versée avant l'achat
    REFUND = "refund"  # l'employé paie, puis se fait rembourser


class RequestStatus(StrEnum):
    SUBMITTED = "submitted"
    PARTIALLY_APPROVED = "partially_approved"
    BLOCKED = "blocked"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    # Accordée, rien d'enregistré encore.
    APPROVED = "approved"
    PAYING = "paying"
    # Payée, mais un justificatif manque ou un reste d'avance est à rendre.
    TO_JUSTIFY = "to_justify"
    CLOSED = "closed"
    EXPIRED = "expired"


OPEN = frozenset({RequestStatus.APPROVED, RequestStatus.PAYING, RequestStatus.TO_JUSTIFY})
WAITING = frozenset(
    {RequestStatus.SUBMITTED, RequestStatus.PARTIALLY_APPROVED, RequestStatus.BLOCKED}
)


@dataclass(frozen=True)
class Payment:
    """Une dépense liée, au montant corrigé (reste d'avance rendu compris)."""

    amount_xaf: Decimal
    # None : à payer ; sinon « paid » ou « cancelled ».
    settled: str | None = None
    has_file: bool = False


@dataclass(frozen=True)
class Request:
    decision: ExpenseStatus
    # Montant accordé, surplus accordés compris.
    granted_xaf: Decimal
    funding: Funding = Funding.COMPANY
    payments: tuple[Payment, ...] = ()
    # Dernier jour avant l'expiration ; None : n'expire pas.
    until: date | None = None
    closed: bool = False
    # Avance : ce que l'achat a vraiment coûté ; None tant que ce n'est pas dit.
    justified_xaf: Decimal | None = None
    # Un surplus attend encore son accord.
    surplus_waiting: bool = False

    @property
    def live(self) -> tuple[Payment, ...]:
        return tuple(p for p in self.payments if p.settled != "cancelled")

    @property
    def used_xaf(self) -> Decimal:
        """Tout ce qui est payé ou à payer."""
        return sum((p.amount_xaf for p in self.live), ZERO)

    @property
    def paid_xaf(self) -> Decimal:
        return sum((p.amount_xaf for p in self.live if p.settled == "paid"), ZERO)

    @property
    def to_return_xaf(self) -> Decimal:
        """Reste d'avance à rendre par l'employé."""
        if self.funding is not Funding.ADVANCE or self.justified_xaf is None:
            return ZERO
        return max(self.paid_xaf - self.justified_xaf, ZERO)

    @property
    def missing_xaf(self) -> Decimal:
        """Ce qui manquait dans l'avance, à compléter par la finance."""
        if self.funding is not Funding.ADVANCE or self.justified_xaf is None:
            return ZERO
        return max(self.justified_xaf - self.used_xaf, ZERO)

    @property
    def unjustified(self) -> bool:
        if self.funding is Funding.ADVANCE:
            return self.paid_xaf > 0 and self.justified_xaf is None
        return any(p.settled == "paid" and not p.has_file for p in self.live)


def status(request: Request, today: date) -> RequestStatus:
    if request.decision is not ExpenseStatus.APPROVED:
        return RequestStatus(request.decision.value)
    if request.closed:
        return RequestStatus.CLOSED
    if not request.live:
        expired = request.until is not None and today > request.until
        return RequestStatus.EXPIRED if expired else RequestStatus.APPROVED
    if request.unjustified or request.to_return_xaf > 0:
        return RequestStatus.TO_JUSTIFY
    return RequestStatus.PAYING


def ceiling(granted: Decimal, margin_percent: int) -> Decimal:
    """Montant accordé plus la marge, au franc inférieur."""
    return (granted * (100 + margin_percent) / 100).quantize(Decimal(1), ROUND_DOWN)


def engaged(request: Request, today: date) -> Decimal:
    """Réservé et pas encore dépensé."""
    if status(request, today) not in OPEN:
        return ZERO
    if request.funding is Funding.ADVANCE and request.justified_xaf is not None:
        # L'achat est fait : seul un complément reste dû.
        return min(request.missing_xaf, max(request.granted_xaf - request.used_xaf, ZERO))
    return max(request.granted_xaf - request.used_xaf, ZERO)


def spread(
    plan: Iterable[tuple[date, Decimal]], left: Decimal, today: date
) -> list[tuple[date, Decimal]]:
    """L'engagé à ses dates : les versements déjà faits couvrent les premières échéances ; une date
    passée compte aujourd'hui, l'argent étant encore à sortir."""
    found: list[tuple[date, Decimal]] = []
    for due, amount in sorted(plan, reverse=True):
        part = min(amount, left)
        if part <= 0:
            break
        found.append((max(due, today), part))
        left -= part
    return found[::-1]


def exceeds(budget: Decimal | None, counted: Decimal, amount: Decimal) -> bool:
    """Ce montant fait-il dépasser le budget du mois ? (RG-61 ; sans budget, sans effet)"""
    return budget is not None and counted + amount > budget


def check_installments(
    parts: Sequence[tuple[date, Decimal]], total: Decimal, deposit_max_percent: int, today: date
) -> str | None:
    """Motif de refus d'un échéancier, ou None. Le premier versement est l'acompte (RG-66)."""
    if not parts:
        return None
    if not 2 <= len(parts) <= MAX_INSTALLMENTS:
        return f"Un échéancier a de 2 à {MAX_INSTALLMENTS} versements"
    if any(amount <= 0 for _, amount in parts):
        return "Chaque versement a un montant"
    if sum((amount for _, amount in parts), ZERO) != total:
        return "Le total des versements doit être le montant demandé"
    days = [due for due, _ in parts]
    if days != sorted(days) or days[0] < today:
        return "Les versements se suivent, à partir d'aujourd'hui"
    if parts[0][1] * 100 > total * deposit_max_percent:
        return f"L'acompte ne dépasse pas {deposit_max_percent} % du montant"
    return None


def may_add(
    request: Request, amount: Decimal, margin_percent: int, why: str | None, today: date
) -> PolicyDecision:
    """Ajouter un versement de ce montant (RG-64) ; l'éligibilité des personnes est vérifiée à
    part."""
    if status(request, today) not in OPEN:
        return block("Cette demande n'est pas accordée, ou elle est terminée")
    if request.funding is Funding.ADVANCE and request.to_return_xaf > 0:
        return block("Un reste d'avance est à rendre d'abord")
    total = request.used_xaf + amount
    if total > ceiling(request.granted_xaf, margin_percent):
        return block("Au-delà du montant accordé et de la marge : demandez un surplus")
    if total > request.granted_xaf and not why:
        return block("Au-dessus du montant accordé : dites pourquoi")
    return allow(frozenset())


def may_withdraw(
    actor: uuid.UUID, author: uuid.UUID, request: Request, today: date
) -> PolicyDecision:
    """Le demandeur annule tant que rien n'est payé ; ensuite, seule la finance clôture (RG-67)."""
    if actor != author:
        return block("Seul le demandeur annule sa demande")
    current = status(request, today)
    if current not in WAITING | OPEN:
        return block("Cette demande est déjà terminée")
    if request.paid_xaf > 0:
        return block("Un versement est déjà payé : la finance clôture la demande")
    return allow({actor})


def may_justify(request: Request, today: date) -> PolicyDecision:
    if request.funding is not Funding.ADVANCE:
        return block("Joignez le justificatif à la dépense payée")
    if status(request, today) not in OPEN or request.paid_xaf == 0:
        return block("Aucune avance versée à justifier")
    return allow(frozenset())


def may_return(actor: uuid.UUID, payers: frozenset[uuid.UUID], request: Request) -> PolicyDecision:
    """Enregistrer le reste d'une avance, rendu par l'employé."""
    if request.closed or request.to_return_xaf <= 0:
        return block("Rien n'est à rendre")
    if actor not in payers:
        return block("Retour enregistré par la finance, jamais par la personne concernée")
    return allow(payers)


def may_close(
    actor: uuid.UUID,
    payers: frozenset[uuid.UUID],
    request: Request,
    why: str | None,
    today: date,
) -> PolicyDecision:
    if actor not in payers:
        return block("Clôture réservée à la finance, jamais à la personne concernée")
    if status(request, today) not in OPEN or request.paid_xaf == 0:
        return block("Rien n'est payé : le demandeur peut annuler sa demande")
    if any(p.settled is None for p in request.live):
        return block("Un versement est encore à payer")
    if request.unjustified:
        return block("Un justificatif manque")
    if request.to_return_xaf > 0:
        return block("Un reste d'avance est à rendre")
    if request.surplus_waiting:
        return block("Un surplus attend sa validation")
    if request.missing_xaf > 0 and not why:
        return block("Il manque de l'argent à l'employé : complétez, ou dites pourquoi")
    return allow(payers)


def may_extend(
    actor: uuid.UUID, validators: frozenset[uuid.UUID], request: Request, today: date
) -> PolicyDecision:
    """Un valideur redonne du temps à une demande accordée sans paiement (RG-68)."""
    if request.until is None or request.live:
        return block("Cette demande n'expire pas")
    if status(request, today) not in (RequestStatus.APPROVED, RequestStatus.EXPIRED):
        return block("Cette demande n'est pas accordée, ou elle est terminée")
    if today < request.until - timedelta(days=EXPIRY_NOTICE_DAYS):
        return block("Il reste du temps : à prolonger la dernière semaine")
    if actor not in validators:
        return block("Prolongation réservée à un valideur de la demande")
    return allow(validators)


def until(granted_on: date, expiry_days: int) -> date | None:
    """Dernier jour pour un premier versement ; 0 jour : jamais d'expiration."""
    return granted_on + timedelta(days=expiry_days) if expiry_days else None


def pay_by(request: Request, wanted_on: date, plan: Sequence[date], today: date) -> date | None:
    """Quand la finance doit verser la suite, ou None si rien ne l'attend encore. Sans échéancier :
    dès l'accord. Un remboursement attend l'achat ; les achats suivants, leur facture."""
    if (
        request.funding is Funding.REFUND
        or status(request, today) not in OPEN
        or request.used_xaf >= request.granted_xaf
        or request.justified_xaf is not None
    ):
        return None
    made = len(request.live)
    if not plan:
        return wanted_on if made == 0 else None
    if made >= len(plan):
        return None
    due = sorted(plan)[made]
    return due if due - timedelta(days=INSTALLMENT_NOTICE_DAYS) <= today else None


def late_advance(request: Request, wanted_on: date, today: date) -> bool:
    """Avance pas encore versée la veille de la date souhaitée."""
    return (
        request.funding is Funding.ADVANCE
        and status(request, today) in OPEN
        and request.paid_xaf == 0
        and today >= wanted_on - timedelta(days=1)
    )


# --- Bénéficiaires extérieurs (RG-65) ---


class PayeeStatus(StrEnum):
    TO_VERIFY = "to_verify"
    VERIFIED = "verified"
    ARCHIVED = "archived"


@dataclass(frozen=True)
class Payee:
    # Dernier moyen de paiement saisi, et par qui ; aucun : payé en espèces ou par carte.
    method: uuid.UUID | None
    recorded_by: uuid.UUID
    # Moyens déjà vérifiés par la finance (None : vérifié sans moyen de paiement).
    verified: frozenset[uuid.UUID | None] = frozenset()
    archived: bool = False


def payee_status(payee: Payee) -> PayeeStatus:
    if payee.archived:
        return PayeeStatus.ARCHIVED
    # La vérification porte sur ces coordonnées-là : en changer la retire.
    return PayeeStatus.VERIFIED if payee.method in payee.verified else PayeeStatus.TO_VERIFY


def may_verify(actor: uuid.UUID, payee: Payee, finance: frozenset[uuid.UUID]) -> PolicyDecision:
    if payee_status(payee) is not PayeeStatus.TO_VERIFY:
        return block("Ce bénéficiaire n'est pas à vérifier")
    eligible = finance - {payee.recorded_by}
    if not eligible:
        return block("Aucun membre de la finance éligible : vérification bloquée, alerte envoyée")
    if actor not in eligible:
        return block("Vérification par la finance, jamais par qui a saisi les coordonnées")
    return allow(eligible)


def may_change_payee(
    actor: uuid.UUID, creator: uuid.UUID, payee: Payee, finance: frozenset[uuid.UUID]
) -> PolicyDecision:
    if payee.archived:
        return block("Ce bénéficiaire est archivé")
    if actor != creator and actor not in finance:
        return block("Modification réservée à la finance et à qui a créé le bénéficiaire")
    return allow(finance | {creator})
