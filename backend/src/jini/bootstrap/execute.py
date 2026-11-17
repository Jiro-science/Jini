"""Exécution de l'initialisation (D34, D52, ADR-0022, RG-35).

Dans une seule transaction, sous un verrou propre à l'initialisation :
1. refus si une initialisation est en attente ou confirmée (RG-35) ;
2. comptes Zitadel retrouvés (même adresse) ou créés, par le compte de service (ADR-0020) ;
3. pôles, comptes Jini, fiches, fonctions et qualités datées, toutes reliées à l'exécution :
   elles n'ouvrent aucun droit avant la confirmation du Président et d'un fondateur ;
4. trace chaînée de chaque création, avec des UUID et des codes seulement (D48).

Après la validation de la transaction, chaque compte pas encore activé reçoit son invitation.
Un échec d'envoi n'annule rien : il est compté et signalé, sans donnée personnelle au journal.

Si la transaction échoue après la création de comptes dans Zitadel, une nouvelle exécution les
retrouve par leur adresse : rien n'est créé deux fois.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session

from jini.audit.journal import Category, record_event
from jini.bootstrap.models import BootstrapRun
from jini.bootstrap.plan import PersonPlan, Plan
from jini.bootstrap.status import blocking_run
from jini.identity.models import CapacityAssignment, FunctionAssignment, User
from jini.identity.zitadel_accounts import IdentityAccounts
from jini.identity.zitadel_config import ZitadelConfigError
from jini.integrity.anchoring import request_anchor
from jini.mail import AccountInvitation, IdentityUserId, MailSender, MailSendError
from jini.organisation.models import Department, PersonProfile
from jini.organisation.routes import slug, unique_code

logger = logging.getLogger("jini.bootstrap")

# Le Gabon vit à UTC+1 toute l'année : une date du fichier commence à minuit, heure de Libreville.
LIBREVILLE = timezone(timedelta(hours=1))
RATIONALE = "Initialisation à partir du fichier relu par le Président et un fondateur (ADR-0022)"


class BootstrapRefusedError(RuntimeError):
    """Une initialisation en attente ou confirmée existe déjà (RG-35)."""


@dataclass(frozen=True)
class Outcome:
    run_id: uuid.UUID
    accounts_created: int
    accounts_reused: int
    invitations_sent: int
    invitations_failed: int


@dataclass(frozen=True)
class _Invitation:
    user_id: uuid.UUID
    subject: str
    email: str


def start_of(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=LIBREVILLE)


def _departments(db: Session, plan: Plan, instant: datetime) -> dict[str, uuid.UUID]:
    """Pôles du fichier : un pôle actif du même nom est réutilisé (nouvelle exécution)."""
    ids: dict[str, uuid.UUID] = {}
    for name in plan.departments:
        existing = db.scalar(
            select(Department.id).where(
                Department.active, func.lower(Department.name) == name.lower()
            )
        )
        if existing is not None:
            ids[name] = existing
            continue
        department = Department(
            code=unique_code(db, name),
            name=name,
            active=True,
            created_at=instant,
            updated_at=instant,
        )
        db.add(department)
        db.flush()
        record_event(
            db,
            category=Category.BUSINESS,
            action="department.created",
            actor_id=None,
            resource_type="department",
            resource_id=department.id,
            occurred_at=instant,
            after={"code": department.code, "name": slug(name), "active": True},
            rationale=RATIONALE,
        )
        ids[name] = department.id
    return ids


def _user(db: Session, subject: str, instant: datetime) -> tuple[User, bool]:
    user = db.scalar(select(User).where(User.idp_subject == subject))
    if user is not None:
        return user, False
    user = User(idp_subject=subject, status="active", created_at=instant)
    db.add(user)
    db.flush()
    return user, True


def _profile(db: Session, user_id: uuid.UUID, person: PersonPlan, instant: datetime) -> None:
    profile = db.get(PersonProfile, user_id)
    if profile is None:
        db.add(
            PersonProfile(
                user_id=user_id,
                given_name=person.given_name,
                family_name=person.family_name,
                email=person.email,
                created_at=instant,
                updated_at=instant,
            )
        )
    else:
        profile.given_name, profile.family_name = person.given_name, person.family_name
        profile.email, profile.updated_at = person.email, instant


def execute(
    plan: Plan,
    *,
    engine: Engine,
    accounts: IdentityAccounts,
    sender: MailSender,
    clock: Callable[[], datetime],
) -> Outcome:
    instant = clock()
    invitations: list[_Invitation] = []
    created = reused = 0
    with Session(engine) as db, db.begin():
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('jini.bootstrap', 0))"))
        if blocking_run(db) is not None:
            raise BootstrapRefusedError("Une initialisation en attente ou confirmée existe déjà")
        subjects = [
            accounts.ensure_person(p.given_name, p.family_name, p.email) for p in plan.people
        ]
        departments = _departments(db, plan, instant)
        run = BootstrapRun(file_sha256=plan.file_sha256, executed_at=instant)
        db.add(run)
        db.flush()
        functions = capacities = 0
        for person, subject in zip(plan.people, subjects, strict=True):
            user, is_new = _user(db, subject, instant)
            if is_new:
                created += 1
            else:
                reused += 1
            _profile(db, user.id, person, instant)
            for f in person.functions:
                assignment = FunctionAssignment(
                    user_id=user.id,
                    function=f.function.value,
                    department_id=departments[f.department] if f.department else None,
                    started_at=start_of(f.since),
                    bootstrap_run_id=run.id,
                    created_at=instant,
                )
                db.add(assignment)
                db.flush()
                record_event(
                    db,
                    category=Category.BUSINESS,
                    action="function_assignment.created",
                    actor_id=None,
                    resource_type="function_assignment",
                    resource_id=assignment.id,
                    occurred_at=instant,
                    after={
                        "user_id": user.id,
                        "function": f.function.value,
                        "department_id": assignment.department_id,
                        "started_at": assignment.started_at,
                        "bootstrap_run_id": run.id,
                    },
                    rationale=RATIONALE,
                )
                functions += 1
            for c in person.capacities:
                capacity = CapacityAssignment(
                    user_id=user.id,
                    capacity=c.capacity.value,
                    started_at=start_of(c.since),
                    bootstrap_run_id=run.id,
                    created_at=instant,
                )
                db.add(capacity)
                db.flush()
                record_event(
                    db,
                    category=Category.BUSINESS,
                    action="capacity_assignment.created",
                    actor_id=None,
                    resource_type="capacity_assignment",
                    resource_id=capacity.id,
                    occurred_at=instant,
                    after={
                        "user_id": user.id,
                        "capacity": c.capacity.value,
                        "started_at": capacity.started_at,
                        "bootstrap_run_id": run.id,
                    },
                    rationale=RATIONALE,
                )
                capacities += 1
            if not accounts.is_activated(subject):
                invitations.append(_Invitation(user.id, subject, person.email))
        record_event(
            db,
            category=Category.BUSINESS,
            action="bootstrap.executed",
            actor_id=None,
            resource_type="bootstrap_run",
            resource_id=run.id,
            occurred_at=instant,
            after={
                "file_sha256": plan.file_sha256.hex(),
                "people": len(plan.people),
                "departments": len(plan.departments),
                "functions": functions,
                "capacities": capacities,
            },
            rationale=RATIONALE,
        )
        # Ancrage immédiat (SPEC §3.4, ADR-0025) : demandé dans la même transaction, fait par le
        # worker à la minute suivante.
        request_anchor(db, "bootstrap.executed", instant)
        run_id = run.id

    sent = failed = 0
    for invitation in invitations:
        try:
            code = accounts.invitation_code(invitation.subject)
            sender.send(
                (invitation.email,), AccountInvitation(IdentityUserId(invitation.subject), code)
            )
        except (ZitadelConfigError, MailSendError, ValueError) as exc:
            failed += 1
            logger.warning(
                "Invitation non envoyée (compte %s) : %s", invitation.user_id, type(exc).__name__
            )
            continue
        sent += 1
        with Session(engine) as db, db.begin():
            record_event(
                db,
                category=Category.SECURITY,
                action="account.invited",
                actor_id=None,
                resource_type="user",
                resource_id=invitation.user_id,
                occurred_at=clock(),
                after={"bootstrap_run_id": run_id},
            )
    return Outcome(run_id, created, reused, sent, failed)
