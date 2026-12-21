"""Comptes de démonstration Render (ADR-0050) : relance sans doublon, traces sans acteur humain,
aucune session fabriquée, garde-fous avant tout appel extérieur."""

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from jini.audit.models import AuditEvent
from jini.demo import remote
from jini.demo.people import PEOPLE
from jini.identity.models import CapacityAssignment, FunctionAssignment, User, UserSession

from .test_demo_seed import leave_no_trace as leave_no_trace


def _count(db: Session, model: type, user_ids: list[uuid.UUID]) -> int:
    return db.scalar(select(func.count()).select_from(model).where(model.user_id.in_(user_ids)))


@pytest.mark.usefixtures("leave_no_trace")
def test_a_second_import_creates_nothing_and_no_human_acts(app_engine: Engine) -> None:
    subjects = {p.username: f"demo-{uuid.uuid4()}" for p in PEOPLE}
    instant = datetime.now(UTC)
    with Session(app_engine) as db, db.begin():
        first = remote.import_accounts(db, subjects, instant)
    with Session(app_engine) as db, db.begin():
        second = remote.import_accounts(db, subjects, instant)

    roles = sum(bool(p.function) + bool(p.capacity) for p in PEOPLE)
    assert (first.accounts_created, first.assignments_created) == (len(PEOPLE), roles)
    assert (second.accounts_created, second.accounts_reused, second.assignments_created) == (
        0,
        len(PEOPLE),
        0,
    )
    with Session(app_engine) as db:
        ids = list(db.scalars(select(User.id).where(User.idp_subject.in_(subjects.values()))))
        assert len(ids) == len(PEOPLE)
        assert _count(db, FunctionAssignment, ids) + _count(db, CapacityAssignment, ids) == roles
        # Aucune session ni preuve de connexion fabriquée.
        assert _count(db, UserSession, ids) == 0
        # Rôles effectifs tout de suite : aucun rattachement à une initialisation à confirmer.
        assert not db.scalar(
            select(func.count())
            .select_from(FunctionAssignment)
            .where(
                FunctionAssignment.user_id.in_(ids), FunctionAssignment.bootstrap_run_id.isnot(None)
            )
        )
        imported = db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "demo.fixture.imported", AuditEvent.occurred_at >= instant
            )
        ).all()
        assert len(imported) == 1 and imported[0].actor_id is None


def _settings(**changes: object) -> remote.DemoSettings:
    base: dict[str, object] = {
        "environment": "staging",
        "demo_accounts": True,
        "db_name": "jini_render_demo",
        "demo_password": SecretStr("mot-de-passe-long"),
    }
    # Sans les validations du serveur (OIDC, mails…) : seuls les garde-fous de l'import comptent.
    return remote.DemoSettings.model_construct(**(base | changes))


@pytest.mark.parametrize(
    "changes",
    [
        {"environment": "production"},
        {"demo_accounts": False},
        {"db_name": "jini"},
        {"demo_password": SecretStr("court")},
    ],
)
def test_guards_refuse_before_any_call(changes: dict[str, object]) -> None:
    with pytest.raises(remote.DemoRefusedError):
        remote.check(_settings(**changes))


def test_guards_accept_the_render_demo() -> None:
    remote.check(_settings())
