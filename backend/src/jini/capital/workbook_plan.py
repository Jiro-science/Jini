"""Plan d'import du classeur réel « COMPTA » à partir des paramètres choisis (porteur, 17/11/2026).

Les chiffres absents du classeur sont saisis à l'import, jamais devinés :
- `share_value` : valeur d'une action pour la Feuil1 (apports au capital) ;
- `phase_prices` : prix de l'action de chaque phase pour la Feuil3 (promesses) ;
- `charges_nature` : nature des versements de la Feuil2 (charges fixes) ;
- `excess` : sort de chaque excédent versé au-delà du montant à apporter, ligne par ligne ;
- `occurred_on` : date des apports, absente du classeur.

Règles :
- une division qui ne tombe pas juste (438 000 ÷ 10 000 = 43,8 actions) bloque la ligne, sans
  jamais arrondir (porteur) ;
- un excédent attend un choix et un pourquoi (porteur) ;
- une personne inconnue de Jini ne reçoit aucun mouvement au registre ;
- les promesses (Feuil3) et les prêts (Feuil4) ne vont jamais au registre : ils sont gardés avec
  l'import, en attendant une augmentation de capital et le module des prêts.
Module pur : tests/test_workbook_plan.py en est la spécification.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum

from jini.capital.workbook_preview import Kind, PreviewLine, PreviewTable


class ExcessChoice(StrEnum):
    """Sort d'un versement au-delà du montant à apporter (Feuil1)."""

    ADDITIONAL_SUBSCRIPTION = "additional_subscription"  # actions de plus, au même prix
    CURRENT_ACCOUNT = "current_account"  # compte courant d'associé : l'entreprise doit la somme
    LOAN = "loan"  # prêt à l'entreprise, avec ses conditions plus tard (module des prêts)
    DONATION = "donation"  # don : ni dette ni actions
    ERROR_REFUND = "error_refund"  # erreur de versement, à rembourser à la personne
    OTHER = "other"  # autre, décrit dans le pourquoi


class ChargesNature(StrEnum):
    """Nature des versements des cofondateurs pour les charges fixes (Feuil2)."""

    DONATION = "donation"
    CURRENT_ACCOUNT = "current_account"
    LOAN = "loan"
    CAPITAL_CONTRIBUTION = "capital_contribution"  # actions à la valeur choisie
    OTHER = "other"


@dataclass(frozen=True)
class Excess:
    choice: ExcessChoice
    rationale: str


@dataclass(frozen=True)
class Settings:
    share_value: Decimal | None = None
    phase_prices: dict[str, Decimal] = field(default_factory=dict)
    charges_nature: ChargesNature | None = None
    charges_rationale: str | None = None
    # Clé : (feuille, numéro de ligne Excel).
    excess: dict[tuple[str, int], Excess] = field(default_factory=dict)
    occurred_on: date | None = None


@dataclass
class Subscribe:
    """Souscription et libération à proposer au registre (circuit 5.2)."""

    shares: int
    unit_price: Decimal
    subscribed: Decimal
    paid: Decimal


@dataclass
class PlannedLine:
    sheet: str
    line: int
    label: str
    known: bool
    kind: Kind
    subscribe: list[Subscribe] = field(default_factory=list)
    excess: Decimal = Decimal(0)
    excess_choice: ExcessChoice | None = None
    # Feuil3 : actions promises par phase (libellé de colonne → nombre).
    promised: dict[str, int] = field(default_factory=dict)
    amount: Decimal = Decimal(0)
    blocking: list[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return not self.blocking


def shares_for(amount: Decimal, price: Decimal) -> int | None:
    """Nombre d'actions si la division tombe juste ; None sinon (jamais d'arrondi)."""
    if price <= 0:
        return None
    quotient = amount / price
    return int(quotient) if quotient == quotient.to_integral_value() else None


def _paid_column(line: PreviewLine) -> Decimal | None:
    return next((a for c, a in line.amounts.items() if c.endswith("apporte")), None)


def _due_column(line: PreviewLine) -> Decimal | None:
    return next((a for c, a in line.amounts.items() if "a apporter" in c), None)


def _subscribe(amount: Decimal, paid: Decimal, value: Decimal, what: str) -> Subscribe | str:
    shares = shares_for(amount, value)
    if shares is None:
        return f"{what} : {amount} ÷ {value} ne tombe pas juste, ligne bloquée sans arrondi"
    return Subscribe(shares=shares, unit_price=value, subscribed=amount, paid=paid)


def _capital(line: PreviewLine, settings: Settings, sheet: str) -> PlannedLine:
    plan = PlannedLine(sheet, line.line, line.label, line.known, Kind.CAPITAL_CONTRIBUTIONS)
    plan.blocking += line.problems
    due, paid = _due_column(line), _paid_column(line)
    if due is None or paid is None:
        plan.blocking.append("montant à apporter ou apporté absent")
        return plan
    plan.amount = paid
    value = settings.share_value
    if value is None:
        plan.blocking.append("valeur d'une action à saisir")
        return plan
    if due > 0:
        main = _subscribe(due, min(paid, due), value, "souscription")
        if isinstance(main, str):
            plan.blocking.append(main)
        else:
            plan.subscribe.append(main)
    plan.excess = max(paid - due, Decimal(0))
    if plan.excess > 0:
        chosen = settings.excess.get((sheet, line.line))
        if chosen is None:
            plan.blocking.append(f"excédent de {plan.excess} : choisir son sort et dire pourquoi")
        else:
            plan.excess_choice = chosen.choice
            if chosen.choice is ExcessChoice.ADDITIONAL_SUBSCRIPTION:
                extra = _subscribe(plan.excess, plan.excess, value, "souscription complémentaire")
                if isinstance(extra, str):
                    plan.blocking.append(extra)
                else:
                    plan.subscribe.append(extra)
    if not line.known and plan.subscribe:
        plan.blocking.append("personne inconnue de Jini : l'enregistrer comme actionnaire d'abord")
    return plan


def _charges(line: PreviewLine, settings: Settings, sheet: str) -> PlannedLine:
    plan = PlannedLine(sheet, line.line, line.label, line.known, Kind.FIXED_CHARGES)
    plan.blocking += line.problems
    paid = [a for c, a in line.amounts.items() if c.endswith(" / ms") and a is not None]
    plan.amount = sum(paid, Decimal(0))
    nature = settings.charges_nature
    if nature is None:
        plan.blocking.append("nature des versements à choisir (don, compte courant, prêt…)")
        return plan
    if nature is ChargesNature.CAPITAL_CONTRIBUTION and plan.amount > 0:
        if settings.share_value is None:
            plan.blocking.append("valeur d'une action à saisir")
            return plan
        made = _subscribe(plan.amount, plan.amount, settings.share_value, "apport au capital")
        if isinstance(made, str):
            plan.blocking.append(made)
        else:
            plan.subscribe.append(made)
        if not line.known:
            plan.blocking.append(
                "personne inconnue de Jini : l'enregistrer comme actionnaire d'abord"
            )
    return plan


def _promises(line: PreviewLine, settings: Settings, sheet: str) -> PlannedLine:
    plan = PlannedLine(sheet, line.line, line.label, line.known, Kind.INVESTMENT_PROMISES)
    plan.blocking += line.problems
    for column, amount in line.amounts.items():
        if "phase" not in column or not amount:
            continue
        plan.amount += amount
        price = settings.phase_prices.get(column)
        if price is None:
            plan.blocking.append(f"prix de l'action à saisir pour « {column} »")
            continue
        shares = shares_for(amount, price)
        if shares is None:
            plan.blocking.append(
                f"{column} : {amount} ÷ {price} ne tombe pas juste, ligne bloquée sans arrondi"
            )
        else:
            plan.promised[column] = shares
    return plan


def _loans(line: PreviewLine, sheet: str) -> PlannedLine:
    plan = PlannedLine(sheet, line.line, line.label, line.known, Kind.COMPANY_LOANS)
    plan.blocking += line.problems
    debt = next((a for c, a in line.amounts.items() if c == "dette"), None)
    plan.amount = debt or Decimal(0)
    return plan


def plan_workbook(tables: list[PreviewTable], settings: Settings) -> list[PlannedLine]:
    """Ce que l'import ferait, ligne par ligne, avec ce qui bloque ; rien n'est écrit ici."""
    planned: list[PlannedLine] = []
    for table in tables:
        for line in table.lines:
            if table.kind is Kind.CAPITAL_CONTRIBUTIONS:
                planned.append(_capital(line, settings, table.sheet))
            elif table.kind is Kind.FIXED_CHARGES:
                planned.append(_charges(line, settings, table.sheet))
            elif table.kind is Kind.INVESTMENT_PROMISES:
                planned.append(_promises(line, settings, table.sheet))
            elif table.kind is Kind.COMPANY_LOANS:
                planned.append(_loans(line, table.sheet))
    if settings.occurred_on is None:
        for plan in planned:
            if plan.subscribe:
                plan.blocking.append("date des apports à saisir (absente du classeur)")
    return planned


def phase_columns(tables: list[PreviewTable]) -> list[str]:
    """Colonnes de phase rencontrées (à chacune son prix), dans l'ordre du classeur."""
    seen: list[str] = []
    for table in tables:
        if table.kind is Kind.INVESTMENT_PROMISES:
            seen += [c for c in table.columns if "phase" in c and c not in seen]
    return seen
