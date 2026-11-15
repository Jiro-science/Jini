"""Registre des modèles : importe chaque module pour qu'Alembic voie toutes les tables."""

from jini.audit.models import AuditEvent, AuditEventContext
from jini.bootstrap.models import BootstrapReview, BootstrapRun
from jini.db.base import Base
from jini.demo.models import DemoNote
from jini.identity.models import (
    CapacityAssignment,
    FunctionAssignment,
    LoginRequest,
    User,
    UserSession,
)
from jini.organisation.models import Department, PersonProfile

__all__ = [
    "AuditEvent",
    "AuditEventContext",
    "Base",
    "BootstrapReview",
    "BootstrapRun",
    "CapacityAssignment",
    "DemoNote",
    "Department",
    "FunctionAssignment",
    "LoginRequest",
    "PersonProfile",
    "User",
    "UserSession",
]
